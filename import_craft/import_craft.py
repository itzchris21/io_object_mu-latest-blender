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
import bpy
from bpy_extras.io_utils import ImportHelper
from bpy.props import StringProperty, BoolProperty

from ..import_mu import MuImportError
from ..cfgnode import ConfigNode, ConfigNodeError
from ..cfgnode import parse_vector, parse_quaternion
from ..utils import util_collection

from .gamedata import get_gamedata

def craft_collection():
    return util_collection("craft_collection")

def select_objects(obj):
    obj.select_set(True)
    for o in obj.children:
        select_objects(o)

def import_craft(filepath):
    gamedata = get_gamedata()
    try:
        craft = ConfigNode.loadfile(filepath)
    except ConfigNodeError as e:
        raise MuImportError("Craft", e.message)
    scene = bpy.context.scene
    craft_name = craft.GetValue("ship")
    if craft_name[:9] == "#autoLOC_" and craft_name in gamedata.localizations:
        craft_name = gamedata.localizations[craft_name].strip()
    vessel = bpy.data.collections.new(craft_name)
    craft_collection().children.link(vessel)
    root_pos = None
    missing = set()
    for p in craft.GetNodes("PART"):
        pname = p.GetValue("part").split("_")[0]
        pos = parse_vector(p.GetValue("pos"))
        rot = parse_quaternion(p.GetValue("rot"))
        if pname not in gamedata.parts:
            # most likely a part from a mod that is not installed
            missing.add(pname)
            continue
        part = gamedata.parts[pname].get_model()
        if root_pos == None:
            root_pos = pos
        part.location = pos - root_pos
        part.rotation_mode = 'QUATERNION'
        part.rotation_quaternion = rot
        vessel.objects.link(part)
    obj = bpy.data.objects.new(craft_name, None)
    obj.instance_type = 'COLLECTION'
    obj.instance_collection = vessel
    obj.location = bpy.context.scene.cursor.location
    bpy.context.layer_collection.collection.objects.link(obj)
    messages = []
    if missing:
        messages.append(({'WARNING'}, "Parts not found in GameData (skipped): "
                         + ", ".join(sorted(missing))))
    return obj, messages

def collect_hierarchy(obj, objs=None):
    if objs is None:
        objs = []
    objs.append(obj)
    for o in obj.children:
        collect_hierarchy(o, objs)
    return objs

def make_craft_real(context, obj, single_user):
    """Convert the craft's (nested) collection instances into real objects
    so the parts and their meshes can be selected and edited."""
    view_layer = context.view_layer
    for o in view_layer.objects:
        o.select_set(False)
    obj.select_set(True)
    view_layer.objects.active = obj
    # use_hierarchy converts the nested craft -> part -> model instances in
    # one go, use_base_parent keeps the craft object as the root
    bpy.ops.object.duplicates_make_real(use_base_parent=True,
                                        use_hierarchy=True)
    if single_user:
        objs = collect_hierarchy(obj)
        for o in view_layer.objects:
            o.select_set(False)
        for o in objs:
            if o.name in view_layer.objects:
                o.select_set(True)
        # give every part its own copy of its mesh data so editing one
        # part doesn't change all the others of the same type
        bpy.ops.object.make_single_user(type='SELECTED_OBJECTS',
                                        object=True, obdata=True)

def import_craft_op(self, context, filepath, make_real=False,
                    single_user=False):
    operator = self
    undo = bpy.context.preferences.edit.use_global_undo
    bpy.context.preferences.edit.use_global_undo = False

    try:
        obj, messages = import_craft(filepath)
    except MuImportError as e:
        operator.report({'ERROR'}, e.message)
        return {'CANCELLED'}
    else:
        for m in messages:
            operator.report(m[0], m[1])
        if make_real:
            make_craft_real(context, obj, single_user)
        for o in bpy.context.scene.objects:
            o.select_set(False)
        select_objects(obj)
        bpy.context.view_layer.objects.active = obj
        return {'FINISHED'}
    finally:
        bpy.context.preferences.edit.use_global_undo = undo

class KSPMU_OT_ImportCraft(bpy.types.Operator, ImportHelper):
    '''Load a KSP craft file'''
    bl_idname = "import_object.ksp_craft"
    bl_label = "Import Craft"
    bl_description = """Import a KSP .craft (ship) file."""
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".craft"
    filter_glob: StringProperty(default="*.craft", options={'HIDDEN'})

    make_real: BoolProperty(
        name="Editable (real objects)",
        description="Convert the craft's parts from collection instances "
                    "into real objects that can be selected and edited",
        default=False)

    single_user: BoolProperty(
        name="Independent meshes",
        description="Give every part its own copy of its mesh data, so "
                    "editing one part doesn't change the other parts of "
                    "the same type (uses more memory)",
        default=False)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "make_real")
        row = layout.row()
        row.enabled = self.make_real
        row.prop(self, "single_user")

    def execute(self, context):
        keywords = self.as_keywords (ignore=("filter_glob",
                                             "axis_forward", "axis_up"))
        return import_craft_op(self, context, **keywords)

def import_craft_menu_func(self, context):
    self.layout.operator(KSPMU_OT_ImportCraft.bl_idname, text="KSP Craft (.craft)")

classes_to_register = (
    KSPMU_OT_ImportCraft,
)

menus_to_register = (
    (bpy.types.TOPBAR_MT_file_import, import_craft_menu_func),
)
