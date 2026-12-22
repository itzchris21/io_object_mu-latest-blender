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

import bpy

from ..cfgnode import ConfigNode, ConfigNodeError
from ..import_mu.exception import MuImportError
from ..preferences import Preferences
from ..model import Model, model_key
from ..import_mu.textures import texture_extensions
from .part import Part
from ..prop import Prop

def recurse_tree(path, func):
    files = os.listdir(path)
    files.sort()
    for f in files:
        if f[0] in [".", "_"]:
            continue
        p = "/".join((path, f))
        if os.path.isdir(p):
            recurse_tree(p, func)
        else:
            func(p)

class Internal(Part):
    pass

class GameData:
    ModuleManager = "ModuleManager.ConfigCache"

    def get_gdpath(self, path):
        return path[len(self.root)+1:]

    def process_mu(self, path):
        gdpath = self.get_gdpath(path)
        directory, model = os.path.split(gdpath)
        if directory not in self.model_by_path:
            self.model_by_path[directory] = []
        self.model_by_path[directory].append(model[:-3])
        url = gdpath[:-3]
        if url not in self.models:
            self.models[url] = path

    def process_cfgnode(self, path, node):
        if node.name == "PART":
            part = Part(path, node)
            if part.name in self.parts:
                part = self.parts[part.name]
            self.parts[part.name] = part
            part.db = self
        elif node.name == "PROP":
            prop = Prop(path, node)
            if prop.name in self.props:
                prop = self.props[prop.name]
            prop.db = self
            self.props[prop.name] = prop
        elif node.name == "INTERNAL":
            internal = Internal(path, node)
            internal.db = self
            self.internals[internal.name] = internal
        elif node.name == "RESOURCE_DEFINITION":
            res = node
            resname = res.GetValue("name")
            self.resources[resname] = res
        elif node.name == "Localization":
            locs = node.nodes[0]
            for loc in locs.values:
                self.localizations[loc.name] = loc.value

    def process_cfg(self, path):
        if self.use_module_manager:
            return
        try:
            cfg = ConfigNode.loadfile(path)
        except ConfigNodeError as e:
            print(path+e.message)
            return
        if not cfg:
            return
        for node in cfg.nodes:
            gdpath = self.get_gdpath(path)
            self.process_cfgnode(gdpath, node)

    def process_texture(self, path):
        directory, name = os.path.split(path)
        base = os.path.splitext(name)[0].lower()
        if base not in self.textures:
            self.textures[base] = []
        self.textures[base].append((directory, os.path.splitext(name)[0]))

    def find_texture(self, name, near=None):
        """Find a texture by name anywhere in GameData (KSP doesn't require
        textures to be beside the model). Prefer one from the same mod
        (top level GameData directory) as near, a model's path."""
        found = self.textures.get(name.lower())
        if not found:
            return None
        if near:
            mod = self.get_gdpath(near.replace("\\", "/")).split("/")[0]
            for directory, base in found:
                if self.get_gdpath(directory).split("/")[0] == mod:
                    return directory, base
        return found[0]

    def texture_map(self, cfgnode):
        """Texture replacements from "texture = old, new" in a MODEL node.

        Returns a dict mapping the old texture's name (lower case, no
        extension) to the new texture's full path (without extension)"""
        texmap = {}
        for value in cfgnode.GetValues("texture"):
            if "," not in value:
                continue
            old, new = [v.strip() for v in value.split(",", 1)]
            old = os.path.splitext(os.path.basename(old))[0].lower()
            new = new.replace("\\", "/")
            if os.path.splitext(new)[1].lower() in texture_extensions:
                new = os.path.splitext(new)[0]
            texmap[old] = "/".join((self.root, new))
        return texmap

    def build_db(self, path):
        path = path.replace("\\", "/")
        if path[-4:].lower() == ".cfg":
            self.process_cfg(path)
            return
        if path[-3:].lower() == ".mu":
            self.process_mu(path)
            return
        if os.path.splitext(path)[1].lower() in texture_extensions:
            self.process_texture(path)
            return

    def parse_module_manager(self, mmcache):
        try:
            cfg = ConfigNode.loadfile(mmcache)
        except ConfigNodeError as e:
            print(mmcache+e.message)
            return False
        
        for node in cfg.nodes:
            name = node.name
            
            if name != "UrlConfig":
                continue
            urlconfig = node.values[0]
            path = urlconfig.value
            for j in node.nodes:
                type = j.name
                if type in {"PART", "PROP", "INTERNAL", "RESOURCE_DEFINITION",
                            "Localization"}:
                    self.process_cfgnode(path, j)
        return True

    def create_db(self):
        mmcache = "/".join((self.root, self.ModuleManager))
        if os.access(mmcache, os.F_OK):
            if self.parse_module_manager(mmcache):
                self.use_module_manager = True
        recurse_tree(self.root, self.build_db)
        for k in self.model_by_path:
            self.model_by_path[k].sort()

    def __init__(self, path):
        self.use_module_manager = False
        path = path.replace("\\", "/")
        if path[-1:] == "/":
            path = path[:-1]
        self.root = path
        self.model_by_path = {}
        self.models = Model.Preloaded()
        self.loaded_models = {}
        self.parts = Part.Preloaded()
        self.props = Prop.Preloaded()
        self.internals = {}
        self.textures = {}
        self.localizations = {}
        self.resources = {}
        self.create_db()

    def model(self, url, texture_map=None):
        """Get the model at url (GameData relative, without .mu).

        A model whose textures are replaced (texture_map) is loaded
        separately from the same model with its own textures."""
        if url not in self.models:
            return None
        key = model_key(url, texture_map)
        model = self.loaded_models.get(key)
        if model is None and key == url and type(self.models[url]) != str:
            # preloaded from the blend file
            model = self.models[url]
        if model is not None and model.is_valid():
            return model
        # not loaded yet, or the model's collection was removed (undo,
        # deleted, new file...)
        path = self.models[url]
        if type(path) != str:
            path = path.path
        if not path:
            # preloaded from the blend file, so can't be reloaded
            return None
        def find_texture(name):
            return self.find_texture(name, path)
        model = Model(path, key, texture_map, find_texture)
        self.loaded_models[key] = model
        return model

gamedata = None

def normalize_gamedata_path(path):
    # The preference is a DIR_PATH, so it may be relative to the blend file
    # ("//...") and, on Windows, use backslashes.
    path = os.path.normpath(bpy.path.abspath(path)) if path else ""
    path = path.replace("\\", "/")
    if path[-1:] == "/":
        path = path[:-1]
    return path

def get_gamedata():
    """Return the GameData database for the GameData path set in the
    add-on's preferences, (re)building it if the path has changed."""
    global gamedata
    path = normalize_gamedata_path(Preferences().GameData)
    if not path:
        raise MuImportError("GameData", "The KSP GameData path is not set. "
                            "Set it in Edit > Preferences > Add-ons > "
                            "Mu model format (KSP).")
    if not os.path.isdir(path):
        raise MuImportError("GameData", f"GameData path \"{path}\" is not "
                            "a directory. Check the path in the add-on's "
                            "preferences.")
    if gamedata is None or gamedata.root != path:
        gamedata = GameData(path)
    return gamedata
