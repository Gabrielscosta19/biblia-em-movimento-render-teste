# Render a frame range of cena_cachoeira.blend with Cycles 8 + OIDN.
# Usage: blender -b cena_cachoeira.blend --python render_anim.py -- <start> <end> <out_dir> [max_s_per_frame]
# Stops early if any single frame exceeds max_s_per_frame (default 60 s).
import bpy, sys, time, os

args = sys.argv[sys.argv.index("--") + 1:]
start, end, out_dir = int(args[0]), int(args[1]), args[2]
max_s = float(args[3]) if len(args) > 3 else 60.0
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 8
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    print("DENOISER: OPENIMAGEDENOISE")
except TypeError:
    scene.cycles.use_denoising = False
    print("DENOISER: NONE AVAILABLE")
scene.cycles.use_adaptive_sampling = False
os.makedirs(out_dir, exist_ok=True)
for f in range(start, end + 1):
    scene.frame_set(f)
    scene.render.filepath = os.path.join(out_dir, "frame_%04d.png" % f)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    dt = time.time() - t0
    print("FRAME_DONE frame=%d seconds=%.1f out=%s" % (f, dt, scene.render.filepath), flush=True)
    if dt > max_s:
        print("STOP: frame %d took %.1f s > %.1f s limit" % (f, dt, max_s), flush=True)
        break
print("RENDER_RANGE_DONE %d-%d" % (start, end))
