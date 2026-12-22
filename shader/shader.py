# vim:ts=4:et
# ##### BEGIN GPL LICENSE BLOCK #####
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU General Public License
#  as published by the Free Software Foundation; either version 2
#  of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program; if not, write to the Free Software Foundation,
#  Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301, USA.
#
# ##### END GPL LICENSE BLOCK #####

# <pep8 compliant>

import sys, traceback

import bpy
from bpy.types import bpy_prop_array
from mathutils import Vector

from .shader_config import shader_configs

typemap = {
    'VALUE': "NodeSocketFloat",
    'RGBA': "NodeSocketColor",
    'SHADER': "NodeSocketShader",
}

use_index = { None, "Vector", "Value", "Shader" }

# Node types that no longer exist in current Blender, mapped to their
# replacement and to the renames of their input and output sockets.
legacy_nodes = {
    # removed in Blender 4.0/5.0, replaced by the Separate/Combine Color nodes
    "ShaderNodeSeparateRGB": ("ShaderNodeSeparateColor",
                              {"Image": "Color"},
                              {"R": "Red", "G": "Green", "B": "Blue"}),
    "ShaderNodeCombineRGB": ("ShaderNodeCombineColor",
                             {"R": "Red", "G": "Green", "B": "Blue"},
                             {"Image": "Color"}),
}

# Sockets renamed in place (node type unchanged)
legacy_sockets = {
    # Principled BSDF v2 (Blender 4.0)
    "ShaderNodeBsdfPrincipled": ({
        "Specular": "Specular IOR Level",
        "Subsurface": "Subsurface Weight",
        "Subsurface Color": None,
        "Transmission": "Transmission Weight",
        "Clearcoat": "Coat Weight",
        "Clearcoat Roughness": "Coat Roughness",
        "Clearcoat Normal": "Coat Normal",
        "Sheen": "Sheen Weight",
        "Emission": "Emission Color",
    }, {}),
    "ShaderNodeEeveeSpecular": ({
        "Ambient Occlusion": None,  # removed in Blender 4.2
    }, {}),
}

def socket_renames(node):
    """(input, output) socket rename maps for node, which may have been
    created from a legacy node type"""
    if node.bl_idname in legacy_sockets:
        return legacy_sockets[node.bl_idname]
    for old, (new, inputs, outputs) in legacy_nodes.items():
        if node.bl_idname == new:
            return inputs, outputs
    return {}, {}

def lookup_socket(sockets, name, renames):
    if name in sockets:
        return sockets[name]
    if name in renames:
        name = renames[name]
        if name is not None and name in sockets:
            return sockets[name]
    return None

# Material properties removed from Blender, with a function to apply the
# old setting to the current properties.
def set_shadow_method(mat, valstr):
    # Blender 4.2 replaced shadow_method with use_transparent_shadow
    if hasattr(mat, "use_transparent_shadow"):
        mat.use_transparent_shadow = valstr.strip() in {"CLIP", "HASHED"}

def set_blend_method(mat, valstr):
    valstr = valstr.strip()
    if hasattr(mat, "blend_method"):
        mat.blend_method = valstr
    if hasattr(mat, "surface_render_method"):
        # EEVEE (Blender 4.2+)
        if valstr == "BLEND":
            mat.surface_render_method = 'BLENDED'
        else:
            mat.surface_render_method = 'DITHERED'

def set_transparent_back(mat, valstr):
    value = valstr.strip() in {"True", "true"}
    if hasattr(mat, "show_transparent_back"):
        mat.show_transparent_back = value
    elif hasattr(mat, "use_transparency_overlap"):
        mat.use_transparency_overlap = value

legacy_material_props = {
    "shadow_method": set_shadow_method,
    "blend_method": set_blend_method,
    "show_transparent_back": set_transparent_back,
}

# Material properties that were removed and have no replacement
obsolete_material_props = {
    "use_sss_translucency",
}

def parse_value(valstr):
    valstr = valstr.strip()
    if valstr in {"False", "false"}:
        return False
    if valstr in {"True", "true"}:
        return True
    if not valstr or valstr[0].isalpha() or valstr[0] in ["_"]:
        return valstr
    return eval(valstr)

def set_property(obj, prop, valstr):
    if not hasattr(obj, prop):
        print(f"WARNING: {obj} {prop} unknown property (old cfg?)")
        return
    attr = getattr(obj, prop)
    if type(attr) == bool:
        if valstr in {"False", "false"}:
            value = False
        if valstr in {"True", "true"}:
            value = True
    elif type(attr) == str:
        if valstr and valstr[0] in ['"', "'"]:
            value = eval(valstr)
        else:
            value = valstr
    else:
        value = eval(valstr)
    if type(attr) == bpy_prop_array:
        if type(value) not in [list, tuple]:
            # Attempt to convert scalar to tuple of the correct length
            try:
                value = (value,) * len(attr)
            except Exception as e:
                print(f"WARNING: {obj} {prop} simple type for array property could not be converted: {e}")
                value = None
    elif type(attr) == float:
        if type(value) in [list, tuple]:
            print(f"WARNING: {obj} {prop} array type for simple property (old blender?)")
            value = value[0]
    setattr(obj, prop, value)

def find_socket(sockets, sock, renames={}):
    if "," in sock:
        index, name = sock.split(",")
        name = name.strip()
    else:
        index = sock
        name = None
    if name in use_index:
        index = int(index.strip())
        if index < len(sockets):
            return sockets[index]
        return None
    return lookup_socket(sockets, name, renames)

def create_socket(node_tree, name, desc, dir, type):
    if hasattr(node_tree, "interface"):
        # new API as of blender 4.0
        return node_tree.interface.new_socket(name, description=desc,
                                              in_out=dir, socket_type=type)
    else:
        if dir == 'INPUT':
            return node_tree.inputs.new(type, name)
        elif dir == 'OUTPUT':
            return node_tree.outputs.new(type, name)
        else:
            raise RuntimeError

def build_interface(matname, node_tree, ntcfg):
    if ntcfg.HasNode("inputs"):
        inputs = ntcfg.GetNode("inputs")
        for ip in inputs.GetNodes("input"):
            type = typemap[ip.GetValue("type")]
            name = ip.GetValue("name")
            desc = ip.GetValue("description") or ""
            input = create_socket(node_tree, name, desc, "INPUT", type)
            if ip.HasValue("min_value"):
                value = ip.GetValue("min_value")
                set_property(input, "min_value", value)
            if ip.HasValue("max_value"):
                value = ip.GetValue("max_value")
                set_property(input, "max_value", value)
    if ntcfg.HasNode("outputs"):
        outputs = ntcfg.GetNode("outputs")
        for op in outputs.GetNodes("output"):
            type = typemap[op.GetValue("type")]
            name = op.GetValue("name")
            desc = op.GetValue("description") or ""
            create_socket(node_tree, name, desc, "OUTPUT", type)

def build_nodes(matname, node_tree, ntcfg):
    for value in ntcfg.values:
        attr, val = value.name, value.value
        if attr == "name":
            continue
        set_property(node_tree, attr, val)
    if not ntcfg.HasNode("nodes"):
        return
    refs = []
    nodes = node_tree.nodes
    for n in ntcfg.GetNode("nodes").nodes:
        sntype, sndata, line = n.name, n, n.line
        if sntype in legacy_nodes:
            sntype = legacy_nodes[sntype][0]
        sn = nodes.new(sntype)
        in_renames, out_renames = socket_renames(sn)
        for snvalue in sndata.values:
            a, v = snvalue.name, snvalue.value
            v = v.strip()
            if a == "parent":
                refs.append((sn, a, v))
                continue
            elif a == "node_tree":
                sn.node_tree = bpy.data.node_groups[v]
            else:
                set_property(sn, a, v)
        if sndata.HasNode("inputs"):
            input_nodes = sndata.GetNode("inputs").GetNodes("input")
            if sntype == "ShaderNodeVectorMath":
                # blender 2.82 has only 2 vector and 1 float input nodes
                # but blender 2.90 (2.83?) has 3 vector inputs
                # fortunately, the affects only the wrap operation which
                # none of the shaders use
                if len(sn.inputs) < 4:
                    del input_nodes[2]
            for i,ip in enumerate(input_nodes):
                if ip.HasValue("default_value"):
                    if sntype == "NodeReroute":
                        continue
                    value = ip.GetValue("default_value")
                    name = ip.GetValue("name")
                    if name in in_renames and in_renames[name] is None:
                        # input removed from blender, nothing to set
                        continue
                    if name in use_index:
                        input = sn.inputs[i]
                    elif lookup_socket(sn.inputs, name, in_renames):
                        input = lookup_socket(sn.inputs, name, in_renames)
                    elif sntype == "ShaderNodeVectorMath" and name == "Scale":
                        input = sn.inputs[1]
                        set_property(input, "default_value", value)
                    else:
                        print(f"WARNING: {name} unknown input (old cfg?)")
                        continue
                    set_property (input, "default_value", value)
        if sndata.HasNode("outputs"):
            for i,op in enumerate(sndata.GetNode("outputs").GetNodes("output")):
                if op.HasValue("default_value"):
                    if sntype == "NodeReroute":
                        continue
                    value = op.GetValue("default_value")
                    set_property(sn.outputs[i], "default_value", value)
    for r in refs:
        if r[1] == "parent" and r[2] in nodes:
            setattr(r[0], r[1], nodes[r[2]])
    if not ntcfg.HasNode("links"):
        return
    links = node_tree.links
    linknodes = ntcfg.GetNode("links")
    for ln in linknodes.GetNodes("link"):
        from_node = nodes[ln.GetValue("from_node")]
        to_node = nodes[ln.GetValue("to_node")]
        from_socket = find_socket(from_node.outputs, ln.GetValue("from_socket"),
                                  socket_renames(from_node)[1])
        to_socket = find_socket(to_node.inputs, ln.GetValue("to_socket"),
                                socket_renames(to_node)[0])
        if from_socket and to_socket:
            links.new(from_socket, to_socket)
        else:
            print(f"WARNING: {matname}: could not link "
                  f"{ln.GetValue('from_node')}:{ln.GetValue('from_socket')} -> "
                  f"{ln.GetValue('to_node')}:{ln.GetValue('to_socket')}")

def call_update(item, prop, context):
    annotations = item.__annotations__[prop]
    if hasattr(annotations, "keywords"):
        keywords = annotations.keywords
    else:
        keywords = annotations[1]
    keywords["update"](item, context)

def set_tex(mu, dst, src, context):
    try:
        if src.index < 0:
            raise IndexError  # ick, but it works
        tex = mu.textures[src.index]
        images = getattr(mu, "texture_images", {})
        if src.index in images:
            # the name of the image actually loaded for the texture (may
            # have a .NNN suffix if another texture had the same name)
            dst.tex = images[src.index]
        elif tex.name[-4:] in [".dds", ".png", ".tga", ".mbm"]:
            dst.tex = tex.name[:-4]
        else:
            dst.tex = tex.name
        
        # Ensure tex.type is 0/1 or True/False
        if tex.type in [0, 1]:
            dst.type = tex.type
        else:
            # Convert to a boolean or 0/1
            dst.type = bool(tex.type)
        
    except IndexError:
        pass
    
    if dst.tex in bpy.data.images:
        dst.rgbNorm = not bpy.data.images[dst.tex].muimageprop.convertNorm
    dst.scale = src.scale
    dst.offset = src.offset
    if context.material.node_tree:
        call_update(dst, "tex", context)
        # other properties are all updated in the one updater
        call_update(dst, "rgbNorm", context)

def make_shader_prop(muprop, blendprop, context):
    for k in muprop:
        item = blendprop.add()
        item.name = k
        item.value = muprop[k]
        if context.material.node_tree:
            call_update(item, "value", context)

def make_shader_tex_prop(mu, muprop, blendprop, context):
    for k in muprop:
        item = blendprop.add()
        item.name = k
        set_tex(mu, item, muprop[k], context)

def fallback_shader(texture_names):
    """Pick a known KSP shader to display a material whose shader there is
    no config for (eg, mod shaders such as Textures Unlimited's, or Unity's
    Standard shader), from the textures the material uses. The material
    keeps its own shader name and properties, so it exports unchanged."""
    bump = "_BumpMap" in texture_names
    emissive = "_Emissive" in texture_names
    if bump and emissive:
        return "KSP/Emissive/Bumped Specular"
    if bump:
        return "KSP/Bumped"
    if emissive:
        return "KSP/Emissive/Diffuse"
    return "KSP/Diffuse"

def create_nodes(mat, fallback=None):
    shaderName = mat.mumatprop.shaderName
    if shaderName not in shader_configs:
        if fallback is None:
            fallback = fallback_shader(mat.mumatprop.texture.properties.keys())
        print(f"WARNING: unknown shader: {shaderName}, displaying it with {fallback}")
        shaderName = fallback
    if shaderName in shader_configs:
        cfg = shader_configs[shaderName]
        for node_tree_cfg in cfg.GetNodes("node_tree"):
            ntname = node_tree_cfg.GetValue("name")
            if not ntname in bpy.data.node_groups:
                node_tree = bpy.data.node_groups.new(ntname, "ShaderNodeTree")
                build_interface(mat.name, node_tree, node_tree_cfg)
                build_nodes(mat.name, node_tree, node_tree_cfg)
        matcfg = cfg.GetNode("Material")
        for value in matcfg.values:
            name, val = value.name, value.value
            if name in legacy_material_props:
                legacy_material_props[name](mat, val)
            elif name in obsolete_material_props and not hasattr(mat, name):
                pass
            elif name == "use_nodes" and not hasattr(mat, name):
                # Blender 5.0+: materials always use nodes
                pass
            else:
                set_property(mat, name, val)
        if getattr(mat, "use_nodes", True):
            links = mat.node_tree.links
            nodes = mat.node_tree.nodes
            while len(links):
                links.remove(links[0])
            while len(nodes):
                nodes.remove(nodes[0])
        if getattr(mat, "use_nodes", True) and matcfg.HasNode("node_tree"):
            build_nodes(mat.name, mat.node_tree, matcfg.GetNode("node_tree"))
    else:
        print(f"WARNING: unknown shader: {shaderName}")

def make_shader4(mumat, mu):
    mat = bpy.data.materials.new(mumat.name)
    matprops = mat.mumatprop
    matprops.shaderName = mumat.shaderName
    create_nodes(mat, fallback_shader(mumat.textureProperties.keys()))
    class Context:
        pass
    ctx = Context()
    ctx.material = mat
    make_shader_prop(mumat.colorProperties, matprops.color.properties, ctx)
    make_shader_prop(mumat.vectorProperties, matprops.vector.properties, ctx)
    make_shader_prop(mumat.floatProperties2, matprops.float2.properties, ctx)
    make_shader_prop(mumat.floatProperties3, matprops.float3.properties, ctx)
    make_shader_tex_prop(mu, mumat.textureProperties, matprops.texture.properties, ctx)
    return mat

def make_shader(mumat, mu):
    return make_shader4(mumat, mu)
