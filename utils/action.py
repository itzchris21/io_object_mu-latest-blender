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

# Helpers for Blender's layered/slotted Actions (Blender 4.4+). As of
# Blender 5.0 the legacy Action.fcurves API is gone: F-Curves live in a
# channelbag owned by a keyframe strip on a layer, and are bound to an ID
# through an action slot. These helpers hide that, and fall back to the old
# API on older Blender versions.

import bpy

def is_layered(action):
    return not hasattr(action, "fcurves") and hasattr(action, "layers")

def _channelbag(action, slot, create=False):
    if create:
        from bpy_extras import anim_utils
        if hasattr(anim_utils, "action_ensure_channelbag_for_slot"):
            return anim_utils.action_ensure_channelbag_for_slot(action, slot)
        if not action.layers:
            action.layers.new("Layer")
        layer = action.layers[0]
        if not layer.strips:
            layer.strips.new(type='KEYFRAME')
        strip = layer.strips[0]
        return strip.channelbag(slot, ensure=True)
    for layer in action.layers:
        for strip in layer.strips:
            if strip.type != 'KEYFRAME':
                continue
            cbag = strip.channelbag(slot)
            if cbag:
                return cbag
    return None

def action_fcurves(action, slot=None):
    """Return a list of the F-Curves of action.

    If slot is given (and the action is layered), only the F-Curves for
    that slot are returned, otherwise those of every slot."""
    if action is None:
        return []
    if not is_layered(action):
        return list(action.fcurves)
    slots = [slot] if slot else list(action.slots)
    fcurves = []
    for s in slots:
        cbag = _channelbag(action, s)
        if cbag:
            fcurves.extend(cbag.fcurves)
    return fcurves

def strip_fcurves(strip):
    """F-Curves of the action used by an NLA strip"""
    return action_fcurves(strip.action, getattr(strip, "action_slot", None))

def ensure_action_slot(action, id):
    """Get (creating if needed) the slot of action used for id.

    Returns None on Blender versions without slotted actions."""
    if not hasattr(action, "slots"):
        return None
    for slot in action.slots:
        if slot.target_id_type == id.id_type and slot.name_display == id.name:
            return slot
    return action.slots.new(id.id_type, id.name)

def new_fcurve(action, id, data_path, index):
    """Create a new F-Curve in action for animating id"""
    if not is_layered(action):
        return action.fcurves.new(data_path=data_path, index=index)
    slot = ensure_action_slot(action, id)
    cbag = _channelbag(action, slot, create=True)
    return cbag.fcurves.new(data_path, index=index)

def assign_strip_slot(strip, id):
    """Bind an NLA strip's action to the slot for id"""
    if hasattr(strip, "action_slot") and strip.action:
        slot = ensure_action_slot(strip.action, id)
        if strip.action_slot != slot:
            strip.action_slot = slot
