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

from struct import unpack
import os.path

import bpy
from mathutils import Vector

def load_mbm(mbmpath):
    mbmfile = open(mbmpath, "rb")
    header = mbmfile.read(20)
    magic, width, height, bump, bpp = unpack("<5i", header)
    if magic != 0x50534b03: # "\x03KSP" as little endian
        return 0, 0, []
    if bpp == 32:
        pixels = mbmfile.read(width * height * 4)
    elif bpp == 24:
        pixels = [0, 0, 0, 255] * width * height
        for i in range(width * height):
            p = mbmfile.read(3)
            l = i * 4
            pixels[l:l+3] = list(p)
    else:
        return 0, 0, []
    return width, height, pixels

def find_loaded_image(path):
    """Find an image already loaded from path (the same texture is often
    used by several models)"""
    path = os.path.normcase(os.path.abspath(path))
    for img in bpy.data.images:
        if not img.filepath:
            continue
        imgpath = os.path.normcase(os.path.abspath(bpy.path.abspath(img.filepath)))
        if imgpath == path:
            return img
    return None

def load_image(base, ext, path, type):
    """Load path/base+ext, returning the blender image or None.

    The image is named base, but if another image already has that name
    (eg, a texture with the same name from another model or mod), blender
    will add a .NNN suffix, so always use the returned image's name."""
    name = base + ext
    path = os.path.join(path, name)
    if not os.path.isfile(path):
        return None
    img = find_loaded_image(path)
    if img:
        return img
    if ext.lower() in [".dds", ".png", ".tga"]:
        try:
            img = bpy.data.images.load(path)
        except RuntimeError as e:
            print(f"could not load texture {path}: {e}")
            return None
        img.name = base
        img.muimageprop.invertY = False
        if ext.lower() == ".dds":
            img.muimageprop.invertY = True
        pixels = img.pixels[:1024]#256 pixels
        if base[-2:].lower() == "_n" or base[-3:].lower() == "nrm":
            type = 1
    elif ext.lower() == ".mbm":
        w,h, pixels = load_mbm(path)
        if not pixels:
            return None
        img = bpy.data.images.new(base, w, h, alpha=True)
        img.pixels[:] = map(lambda x: x / 255.0, pixels)
        img.pack()
    img.alpha_mode = 'STRAIGHT'
    img.muimageprop.invertY = (ext.lower() == ".dds")
    img.muimageprop.convertNorm = False
    img.colorspace_settings.is_data = False
    if type == 1:
        img.colorspace_settings.is_data = True
        for i in range(min(int(len(pixels)/4), 256)):
            c = 2*Vector(pixels[i*4:i*4+4])-Vector((1, 1, 1, 1))
            if abs(c.x*c.x + c.y*c.y + c.z*c.z - 1) > 0.05:
                img.muimageprop.convertNorm = True
    return img

texture_extensions = [".dds", ".mbm", ".tga", ".png"]

def split_texture_name(name):
    base, ext = os.path.splitext(name)
    if ext.lower() not in texture_extensions:
        # not an extension, just a dot in the name
        base, ext = name, ""
    return base, ext

def load_texture(base, ext, path, type):
    ind = 0
    if ext.lower() in texture_extensions:
        ind = texture_extensions.index(ext.lower())
    lst = texture_extensions[ind:] + texture_extensions[:ind]
    for e in lst:
        img = load_image(base, e, path, type)
        if img:
            return img
    return None

def create_textures(mu, path, texture_map=None, find_texture=None):
    """Load the textures used by the model.

    texture_map maps a texture name (without extension, lower case) to
    the path (without extension) of the texture to use instead, as given
    by "texture = old, new" in a part config's MODEL node.

    find_texture is called with the texture name when the texture is not
    beside the model and returns a (directory, base name) to try, or None
    (KSP finds textures anywhere in GameData).

    Sets mu.texture_images to map each texture's index to the name of the
    blender image that was loaded for it."""
    mu.texture_images = {}
    #texture info is in the top level object
    for index, tex in enumerate(mu.textures):
        base, ext = split_texture_name(tex.name)
        img = None
        if texture_map and base.lower() in texture_map:
            newpath = texture_map[base.lower()]
            img = load_texture(os.path.basename(newpath), "",
                               os.path.dirname(newpath), tex.type)
            if not img:
                print(f"texture replacement {newpath} for {base} not found")
        if not img:
            img = load_texture(base, ext, path, tex.type)
        if not img and find_texture:
            found = find_texture(base)
            if found:
                img = load_texture(found[1], "", found[0], tex.type)
        if img:
            mu.texture_images[index] = img.name
        else:
            print(f"texture {tex.name} not found")
