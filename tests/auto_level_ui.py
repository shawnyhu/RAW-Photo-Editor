# SPDX-License-Identifier: GPL-3.0-or-later
"""Actual native card, histogram drags, automatic toggle and cancel/Undo.

blender --enable-event-simulate --factory-startup --offline-mode -P tests/auto_level_ui.py
Installed copy: omit --factory-startup and append -- --installed.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys
import time
import traceback
import runpy

import bpy
import numpy as np

if '--installed' in sys.argv:
    from bl_ext.user_default import raw_photo_editor as addon
else:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import blender_raw as addon
    addon.register()
from importlib import import_module
ui=import_module(addon.__name__+'.levels_ui')
levels=import_module(addon.__name__+'.levels_node')
effects=addon.native_effects


def shot(label):
    folder=Path(os.environ.get('PHOTO_UI_TEST_SCREENSHOTS',Path(__file__).resolve().parents[1]/'dist'/'auto-level-ui'))
    folder.mkdir(parents=True,exist_ok=True)
    bpy.ops.screen.screenshot(filepath=str(folder/(label+'.png')))


def event(window,kind,value,x=0,y=0):
    window.event_simulate(type=kind,value=value,x=round(x),y=round(y))
    yield
    yield


def click(window,x,y):
    yield from event(window,'MOUSEMOVE','NOTHING',x,y)
    yield from event(window,'LEFTMOUSE','PRESS',x,y)
    yield from event(window,'LEFTMOUSE','RELEASE',x,y)


def run():
    window=bpy.context.window_manager.windows[0]
    bpy.context.preferences.view.show_splash=False
    yield from event(window,'ESC','PRESS')
    yield from event(window,'ESC','RELEASE')
    with bpy.context.temp_override(window=window,area=window.screen.areas[0]):
        assert bpy.ops.blender_raw.new_workspace()=={'FINISHED'}
    while not window.screen.get('photo_editor_navigation_default') or addon.gallery._timers:
        yield
    scene=window.scene
    pixels=np.ones((96,512,4),np.float32)
    values=.12+.46*np.linspace(0,1,512,dtype=np.float32)**3
    pixels[:,:,:3]=values[None,:,None]
    pixels[10:20,10:20]=0
    image=bpy.data.images.new('Levels UI Input',width=512,height=96,alpha=True,float_buffer=True)
    image.pixels.foreach_set(pixels.ravel())
    image.pack()
    image.colorspace_settings.name='Linear Rec.709'
    image.alpha_mode='PREMUL'
    source=effects.create_effect(scene,effects.CUSTOM_TYPE)
    group=source.node_group
    image_node=group.nodes.new('CompositorNodeImage');image_node.image=image
    group.links.new(image_node.outputs['Image'],group.nodes['Effect Output'].inputs['Image'])
    source.show_expanded=False
    first=effects.create_effect(scene,levels.TYPE)
    second=effects.create_effect(scene,levels.TYPE)
    target,other=effects.effect_node(first),effects.effect_node(second)
    first.show_expanded=True
    second.show_expanded=False
    second.enable_for_preview=False;second.enable_for_render=False
    scene.compositor_effects.active=second
    area=next(a for a in window.screen.areas if a.type=='PROPERTIES')
    region=next(r for r in area.regions if r.type=='WINDOW')
    area.spaces.active.context='COMPOSITOR'
    for viewer in (a for a in window.screen.areas if a.type=='IMAGE_EDITOR'):
        viewer.spaces.active.show_region_ui=False
    for _ in range(4):yield
    helpers=runpy.run_path(str(Path(__file__).with_name('auto_level.py')),run_name='levels_helpers')
    yield from helpers['viewer_pixels_matches'](scene,helpers['reference'](pixels))
    scale = bpy.context.preferences.system.ui_scale
    top = area.y+area.height
    yield from click(window,area.x+35*scale,top-165*scale)
    for _ in range(20):
        area.tag_redraw();yield
        if ui._cache.get(ui.key(target)) and ui._cache[ui.key(target)].sample:
            break
    shot('00-card-before-scope')
    assert ui._cache[ui.key(target)].sample.low==float(np.float32(.12))
    for _ in range(5):yield
    shot('01-card-auto')
    # Simulate an initial read delayed by a busy compositor past the old
    # interest timeout, followed by one temporary file access error.
    ident=ui.key(target)
    ui._cache.pop(ident)
    ui._interests[ident]=(scene.name,target.id_data.name,target.name,time.monotonic()-4.)
    capture=levels.capture
    attempts=[]
    def interrupted(*args):
        attempts.append(time.monotonic())
        if len(attempts)==1:
            raise OSError('Temporary input failure')
        return capture(*args)
    levels.capture=interrupted
    try:
        for _ in range(50):
            yield
            entry=ui._cache.get(ident)
            if entry and entry.sample:
                break
        assert len(attempts)==2 and entry.sample.low==float(np.float32(.12))
        print('PASS delayed histogram retries a transient read without user action',flush=True)
    finally:
        levels.capture=capture
    # An in-place image edit must invalidate a previously stable scope. Once
    # updated, an idle card must not keep capturing its whole input every tick.
    calls=[]
    capture=levels.capture
    def counted(*args):
        calls.append(time.monotonic())
        return capture(*args)
    levels.capture=counted
    try:
        changed=pixels.copy()
        changed[:,:,:3]=(.2+.5*pixels[:,:,:3])*pixels[:,:,3:4]
        image.pixels.foreach_set(changed.ravel());image.update();image.update_tag()
        yield from helpers['viewer_pixels_matches'](scene,helpers['reference'](changed))
        for _ in range(30):
            yield
            sample=ui._cache[ui.key(target)].sample
            if sample and abs(sample.low-.26)<1e-5:
                break
        assert abs(ui._cache[ui.key(target)].sample.low-.26)<1e-5
        for _ in range(10):yield
        stable=len(calls)
        for _ in range(20):yield
        assert len(calls)==stable,('Idle scope recaptured',stable,len(calls))
        image.pixels.foreach_set(pixels.ravel());image.update();image.update_tag()
        yield from helpers['viewer_pixels_matches'](scene,helpers['reference'](pixels))
        for _ in range(30):
            yield
            sample=ui._cache[ui.key(target)].sample
            if sample and abs(sample.low-.12)<1e-5:
                break
        assert abs(ui._cache[ui.key(target)].sample.low-.12)<1e-5
        print('PASS input histogram follows in-place pixels and stays idle without captures',flush=True)
    finally:
        levels.capture=capture
    # Film/grain may produce negative values outside the visible histogram.
    # They must never shift actual GPU Viewer black away from zero.
    signed=pixels.copy()
    signed[:,:,:3]=np.linspace(0.,.95018,512,dtype=np.float32)[None,:,None]
    signed[:,:,:3]*=signed[:,:,3:4]
    signed[0,0,:3]=-.055117
    image.pixels.foreach_set(signed.ravel());image.update();image.update_tag()
    yield from helpers['viewer_pixels_matches'](scene,helpers['reference'](signed))
    for _ in range(30):
        yield
        sample=ui._cache[ui.key(target)].sample
        if sample and sample.low<-.05:
            break
    sample=ui._cache[ui.key(target)].sample
    assert sample.low<-.05 and ui.points(target,sample)[0]==0.
    assert abs(ui.points(target,sample)[1]-.95018)<1e-5
    viewer=addon.compositor.viewer_image()
    actual=np.asarray(viewer.pixels[:],dtype=np.float32).reshape(96,512,4)
    np.testing.assert_array_equal(actual[1:,0,:3],0.)
    print('PASS negative film tail keeps actual GPU AUTO black at zero and histogram marker at zero',flush=True)
    image.pixels.foreach_set(pixels.ravel());image.update();image.update_tag()
    yield from helpers['viewer_pixels_matches'](scene,helpers['reference'](pixels))
    for _ in range(30):
        yield
        sample=ui._cache[ui.key(target)].sample
        if sample and abs(sample.low-.12)<1e-5:
            break
    with bpy.context.temp_override(window=window,area=area,region=region):
        bpy.ops.ed.undo_push(message='Levels UI fixture')
    # The card is deliberately not the active effect. Drag each native handle
    # without opening an editor, using the factory workspace's control rows.
    chart_width=min(480.,max(128.,region.width/scale-37.))
    w=(chart_width-7.)*15/16*scale
    x=region.x+(region.width-w)/2
    y=top-(214+chart_width/2)*scale
    ax,ay=region.x+.78*region.width,top-194*scale
    first_name=first.name
    baseline=np.linspace(.12,.58,5)
    np.testing.assert_allclose([getattr(target,p) for p in ui._FIELDS],baseline,atol=1.e-6)

    def drag(start,end,cancel=False):
        yield from event(window,'MOUSEMOVE','NOTHING',x+start*w,y)
        yield from event(window,'LEFTMOUSE','PRESS',x+start*w,y)
        assert ui._dragging==ui.key(target),(start,x+start*w,y,ui._dragging)
        yield from event(window,'MOUSEMOVE','NOTHING',x+end*w,y)
        if cancel:
            yield from event(window,'ESC','PRESS',x+end*w,y)
            yield from event(window,'ESC','RELEASE',x+end*w,y)
        yield from event(window,'LEFTMOUSE','RELEASE',x+end*w,y)
        assert ui._dragging is None

    yield from drag(.12,.22,cancel=True)
    assert target.auto_level and target.black_point==0 and target.white_point==1
    yield from drag(.12,.22)
    assert not target.auto_level and abs(target.black_point-.22)<.01,levels.handles(target)
    assert abs(target.white_point-.58)<1e-5
    assert other.auto_level and other.black_point==0 and other.white_point==1
    assert scene.compositor_effects.active==second
    shot('02-black')
    with bpy.context.temp_override(window=window,area=area,region=region):
        assert bpy.ops.ed.undo()=={'FINISHED'}
    target=effects.effect_node(window.scene.compositor_effects[first_name])
    assert target.auto_level
    for _ in range(35):
        area.tag_redraw()
        yield
        entry=ui._cache.get(ui.key(target))
        if entry and entry.sample and not entry.dirty:
            break
    yield from drag(.58,.72)
    assert not target.auto_level and abs(target.white_point-.72)<.01
    yield from click(window,ax,ay)
    assert target.auto_level
    yield from click(window,ax,ay)
    assert not target.auto_level
    np.testing.assert_allclose(levels.handles(target),baseline,atol=1.e-6)
    def with_midpoint(values, middle):
        black,shadow,previous,highlight,white=values
        return (black,np.interp(shadow,[black,previous],[black,middle]),
                middle,np.interp(highlight,[previous,white],[middle,white]),white)

    for i, end in ((1,.20),(2,.39),(3,.51)):
        before=np.asarray(levels.handles(target))
        yield from drag(before[i],end)
        actual=levels.handles(target)
        assert abs(actual[i]-end)<.006
        if i==2:
            np.testing.assert_allclose(actual,with_midpoint(before,actual[2]),atol=1.e-6)
        else:
            before[i]=actual[i]
            np.testing.assert_allclose(actual,before,atol=1.e-6)
    shot('03-handles')
    before=levels.handles(target)
    yield from drag(before[2],.33,cancel=True)
    np.testing.assert_array_equal(levels.handles(target),before)
    # Type a precise value in the native middle field on the row below.
    fx,fy=region.x+region.width/2,y-37*scale
    yield from click(window,fx,fy)
    for kind,char in zip(('PERIOD','THREE','SIX','FIVE'),'.365'):
        window.event_simulate(type=kind,value='PRESS',x=round(fx),y=round(fy),unicode=char)
        window.event_simulate(type=kind,value='RELEASE',x=round(fx),y=round(fy))
        yield
    yield from event(window,'RET','PRESS',fx,fy)
    yield from event(window,'RET','RELEASE',fx,fy)
    assert abs(target.level_midtones-.365)<1.e-6,levels.handles(target)
    np.testing.assert_allclose(levels.handles(target),with_midpoint(before,.365),atol=1.e-6)
    shot('04-numeric-entry')
    # Switching back to Auto always restores the original two-point graph.
    yield from click(window,ax,ay)
    assert target.auto_level
    np.testing.assert_allclose([getattr(target,p) for p in ui._FIELDS],baseline,atol=1.e-6)
    target.level_midtones=.32
    assert not target.auto_level
    np.testing.assert_allclose(levels.handles(target),with_midpoint(baseline,.32),atol=1.e-6)
    print('PASS inline Levels card, five drags, numeric entry, Auto toggle, explicit target, cancel and Undo',flush=True)
    # Loading a .blend clears non-persistent timers. An open Levels card
    # must resume without clicking, editing or manually calling refresh.
    with TemporaryDirectory(prefix='levels-reopened-') as folder:
        filepath=str(Path(folder)/'levels.blend')
        assert bpy.ops.wm.save_as_mainfile(filepath=filepath)=={'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=filepath)=={'FINISHED'}
        yield
        assert bpy.app.timers.is_registered(ui._tick)
        window=bpy.context.window_manager.windows[0]
        target=effects.effect_node(window.scene.compositor_effects[first_name])
        for _ in range(45):
            yield
            entry=ui._cache.get(ui.key(target))
            if entry and entry.sample:
                break
        assert entry and entry.sample and abs(entry.sample.low-.12)<1.e-5
        print('PASS automatic scope resumes after reopening the saved project',flush=True)


steps=run()
deadline=time.monotonic()+180


def tick():
    try:
        assert time.monotonic()<deadline,'Levels UI test timed out'
        next(steps)
        return .12
    except StopIteration:
        bpy.ops.wm.quit_blender()
    except BaseException:
        traceback.print_exc();sys.stdout.flush();sys.stderr.flush();os._exit(1)
    return None


bpy.app.timers.register(tick,first_interval=.5,persistent=True)
