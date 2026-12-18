import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "scripts"))
TEST_DIR = Path(__file__).resolve().parent / ".tmp" / "runtime-helper-tests"
TEST_DIR.mkdir(parents=True, exist_ok=True)

import app


async def test_concurrent_sadtalker_start_single_spawn():
    """Finding F4: concurrent SadTalker starts share one spawn."""
    orig = (app.sadtalker_healthy, app.asyncio.sleep, app.subprocess.Popen,
            app._START_LOCK, app._SADTALKER_PROC)
    calls = []

    class FakeProc:
        def __init__(self, *args, **kwargs):
            self.returncode = None
            calls.append(self)

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = 0

    def fake_popen(*args, **kwargs):
        return FakeProc()

    async def healthy_after_spawn():
        return bool(calls)

    async def quick_sleep(_seconds):
        await orig[1](0)

    app.sadtalker_healthy = healthy_after_spawn
    app.asyncio.sleep = quick_sleep
    app.subprocess.Popen = fake_popen
    app._START_LOCK = asyncio.Lock()
    app._SADTALKER_PROC = None
    try:
        result = await asyncio.gather(*(app.start_sadtalker() for _ in range(3)))
        assert result == [True, True, True], result
        assert len(calls) == 1, len(calls)
        print("concurrent start: one spawn, all callers true")

        calls[0].returncode = 1

        async def healthy_after_restart():
            return len(calls) >= 2

        app.sadtalker_healthy = healthy_after_restart
        assert await app.start_sadtalker() is True
        assert len(calls) == 2, len(calls)
        print("dead process: next start respawns once")
    finally:
        (app.sadtalker_healthy, app.asyncio.sleep, app.subprocess.Popen,
         app._START_LOCK, app._SADTALKER_PROC) = orig


def test_invalid_lipsync_config_raises():
    """Finding F8: invalid lipsync configuration raises a visible error."""
    import lipsync_worker

    original_root = lipsync_worker.ROOT
    bad = TEST_DIR / "f8-bad"
    (bad / "config").mkdir(parents=True, exist_ok=True)
    (bad / "config" / "nora.json").write_text("{not-json", encoding="utf-8")
    lipsync_worker.ROOT = bad
    try:
        try:
            lipsync_worker.load()
        except RuntimeError as exc:
            assert "lipsync configuration invalid" in str(exc), exc
            print("invalid config raises visible error")
        else:
            raise AssertionError("invalid config was swallowed")
    finally:
        lipsync_worker.ROOT = original_root


def test_wav2lip_alpha_patch_only_own_constant():
    """Finding F10: alpha patch touches only the intended ONNX constant."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    import wav2lip_alpha

    src = ROOT / "models" / "wav2lip" / "wav2lip256.onnx"
    original = wav2lip_alpha.alpha_constant(src)
    assert abs(original - 2.0) < 1e-6, original
    dst = TEST_DIR / "wav2lip256_alpha_1_5_test.onnx"
    old = wav2lip_alpha.patch_alpha(src, 1.5, dst)
    assert abs(old - 2.0) < 1e-6 and abs(wav2lip_alpha.alpha_constant(dst) - 1.5) < 1e-6
    assert abs(wav2lip_alpha.alpha_constant(src) - 2.0) < 1e-6
    print("real model copy: only alpha patched, original untouched")

    const_other = helper.make_node(
        "Constant", [], ["other"],
        name="other_constant",
        value=helper.make_tensor("other_val", TensorProto.FLOAT, [], [7.0]))
    const_alpha = helper.make_node(
        "Constant", [], ["/model/Constant_output_0"],
        name="/model/Constant",
        value=helper.make_tensor("alpha_val", TensorProto.FLOAT, [], [2.0]))
    mul = helper.make_node(
        "Mul", ["audio_encoder_out", "/model/Constant_output_0"], ["mul_out"],
        name="/model/Mul")
    add = helper.make_node("Add", ["mul_out", "other"], ["final"], name="Add")
    graph = helper.make_graph(
        [const_other, const_alpha, mul, add], "alpha_test",
        [helper.make_tensor_value_info("audio_encoder_out", TensorProto.FLOAT, [1])],
        [helper.make_tensor_value_info("final", TensorProto.FLOAT, [1])])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 9
    syn_src = TEST_DIR / "synthetic_alpha_src.onnx"
    syn_dst = TEST_DIR / "synthetic_alpha_dst.onnx"
    onnx.save(model, str(syn_src))
    assert abs(wav2lip_alpha.alpha_constant(syn_src) - 2.0) < 1e-6
    wav2lip_alpha.patch_alpha(syn_src, 3.5, syn_dst)
    m2 = onnx.load(str(syn_dst))
    vals = {}
    for node in m2.graph.node:
        if node.op_type == "Constant":
            vals[node.name] = float(numpy_helper.to_array(node.attribute[0].t).flatten()[0])
    assert vals["/model/Constant"] == 3.5, vals
    assert vals["other_constant"] == 7.0, vals
    print("multi-constant synthetic model: only our alpha changed")

    import install_models
    assert install_models.alpha_constant(dst) == 1.5
    print("installer uses the shared alpha helper")


async def test_piper_worker_failure_is_reported():
    """Finding F15: persistent-worker failure must surface, not be swallowed."""
    original = app.ensure_piper_worker

    async def boom():
        raise RuntimeError("Piper Worker test failure: boom")

    async def collect():
        return b"".join([chunk async for chunk in app.tts_stream("Test")])

    try:
        app.ensure_piper_worker = boom
        try:
            await collect()
        except RuntimeError as exc:
            assert "Piper Worker test failure" in str(exc), exc
            print("persistent Piper worker failure is reported")
        else:
            raise AssertionError("Piper worker error was swallowed")
    finally:
        app.ensure_piper_worker = original


asyncio.run(test_concurrent_sadtalker_start_single_spawn())
test_invalid_lipsync_config_raises()
test_wav2lip_alpha_patch_only_own_constant()
asyncio.run(test_piper_worker_failure_is_reported())
print("server runtime helper tests passed")
