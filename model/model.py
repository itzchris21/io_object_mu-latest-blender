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
import os
import zlib
from math import pi

import bpy
from mathutils import Vector, Quaternion

from ..import_mu import import_mu
from ..cfgnode import parse_vector
from ..utils import util_collection, id_is_valid

def compile_model(db, path, type, name, cfg, collection):
    nodes = cfg.GetNodes("MODEL")
    model = bpy.data.collections.new(f"{name}:{type}model")
    if nodes:
        root = bpy.data.objects.new(name+":model", None)
        model.objects.link(root)
        for n in nodes:
            submodelname = n.GetValue("model")
            position = Vector((0, 0, 0))
            rotation = Vector((0, 0, 0))
            scale = Vector((1, 1, 1))
            if n.HasValue("position"):
                position = parse_vector(n.GetValue("position"))
            if n.HasValue("rotation"):
                rotation = parse_vector(n.GetValue("rotation"))
            if n.HasValue("scale"):
                scale = parse_vector(n.GetValue("scale"))
            mdl = db.model(submodelname, db.texture_map(n))
            if not mdl:
                print(f"{name}: model {submodelname} not found in GameData")
                continue
            obj = mdl.instantiate(f"{name}:submodel", position, rotation, scale)
            model.objects.link(obj)
            obj.parent = root
    else:
        mesh = db.model_by_path[path][0]
        url = '/'.join((path, mesh))
        submodel = db.model(url)
        position = Vector((0, 0, 0))
        rotation = Vector((0, 0, 0))
        scale = Vector((1, 1, 1))
        root = submodel.instantiate(f"{name}:submodel", position, rotation, scale)
        model.objects.link(root)
    collection.children.link(model)
    model.mumodelprops.name = name
    model.mumodelprops.type = type
    return model

def model_key(url, texture_map=None):
    """Key (and collection name suffix) for a model loaded with the given
    texture replacements: the same model with different textures needs
    its own copy."""
    if not texture_map:
        return url
    desc = ";".join(f"{k}={v}" for k, v in sorted(texture_map.items()))
    return f"{url}@{zlib.crc32(desc.encode()):08x}"

def loaded_models_collection():
    return util_collection("loaded_models")

def instantiate_model(model, name, loc, rot, scale):
    obj = bpy.data.objects.new(name, None)
    obj.instance_type = 'COLLECTION'
    obj.instance_collection = model
    obj.location = loc
    obj.scale = scale
    if type(rot) == Vector:
        # blender is right-handed, KSP is left-handed
        # FIXME: it might be better to convert the given euler rotation
        # to a quaternion (for consistency)
        # this assumes the rot vector came straight from a ksp cfg file
        # Unity's rotation order is ZXY, which makes it YXZ for blender
        obj.rotation_mode = 'YXZ'
        obj.rotation_euler = -rot.xzy * pi / 180
    else:
        obj.rotation_mode = 'QUATERNION'
        obj.rotation_quaternion = rot
    return obj

class Model:
    @classmethod
    def Preloaded(cls):
        preloaded = {}
        for g in bpy.data.collections:
            if g.name[:6] == "model:":
                url = g.name[6:]
                preloaded[url] = Model(None, url)
        return preloaded
    def __init__(self, path, url, texture_map=None, find_texture=None):
        modelname = "model:" + url
        print(modelname)
        loaded_models = loaded_models_collection()
        model = bpy.data.collections.get(modelname)
        if model is None:
            model = bpy.data.collections.new(modelname)
            loaded_models.children.link(model)
            obj, mu = import_mu(model, path, False, False,
                                texture_map=texture_map,
                                find_texture=find_texture)
            obj.location = Vector((0, 0, 0))
            obj.rotation_quaternion = Quaternion((1,0,0,0))
            obj.scale = Vector((1,1,1))
        self.model = model
        self.path = path
        self.url = url
    def is_valid(self):
        return id_is_valid(self.model)
    def instantiate(self, name, loc, rot, scale):
        return instantiate_model(self.model, name, loc, rot, scale)
