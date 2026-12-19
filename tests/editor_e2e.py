import json, sys, asyncio, shutil, tempfile, subprocess
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    out = Path(sys.argv[2]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        feedback = "--feedback" in sys.argv
        source = (
            "QuayBooth"
            if feedback
            else (
                "TimberQuay"
                if "--structure" in sys.argv
                else "GuildQuay" if "--effects" in sys.argv else "Origin"
            )
        )
        shutil.copytree(out / "Origin", Path(tmp) / "Origin")
        if source != "Origin":
            shutil.copytree(out / source, Path(tmp) / source)
        params = StdioServerParameters(
            **json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "tools/mcp_server.py",
                        "config",
                        "--projects",
                        "--root",
                        tmp,
                        "--voxelier",
                        str(Path(sys.argv[1]).resolve()),
                    ]
                )
            )["mcpServers"]["voxelier"]
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as c:
            await c.initialize()

            from playwright.async_api import async_playwright

            async def call(action, **args):
                result = await c.call_tool(
                    "voxelier_editor", dict(action=action, **args)
                )
                assert not result.isError, str(result.content[0])[:250]
                if action in ("open", "frames"):
                    assert len(result.content) == 4
                return result.structuredContent

            s = await call("open", source=source)
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(channel="msedge")
                page = await browser.new_page(viewport=dict(width=1540, height=830))
                page.on("pageerror", lambda e: print(str(e)[:200], flush=True))
                await page.goto(s["url"])

                async def until(predicate, timeout=30000):
                    for _ in range(timeout // 100):
                        if await page.evaluate("()=>Boolean(" + predicate + ")"):
                            return
                        await asyncio.sleep(0.1)
                    raise AssertionError(
                        (predicate, await page.locator("#error").inner_text())
                    )

                async def ready():
                    await until(
                        "state && !busy && !dirty && !refresh && Array.from(document.images).every(i=>i.naturalWidth===960)"
                    )

                async def shot(name):
                    await ready()
                    await page.screenshot(path=out / (name + ".png"))
                    print(name, await page.locator("#source").inner_text(), flush=True)

                if feedback or "--structure" in sys.argv:
                    s = await call(
                        "camera",
                        seq=s["seq"],
                        eye=[536.5, 516 if feedback else 508, 10.5],
                        target=[536.5, 521, 10.5],
                    )
                    await until("state.seq==" + str(s["seq"]))
                    await ready()
                    await page.locator("#perspective").click()
                    await until("state.selected==='CenterPost'")
                    await ready()
                    s = await call("state")
                    assert s["picked"] == [536, 520, 10], s["picked"]
                    for mode in (
                        ("strong", "weak") if feedback else ("panel", "column")
                    ):
                        batch = json.loads(
                            Path(
                                "examples/chain_booth.json"
                                if feedback
                                else f"examples/break_{mode}.json"
                            ).read_bytes()
                        )
                        if mode == "strong":
                            batch["structure"]["members"]["Stand"]["impactLimit"] = 4000
                        s = await call(
                            "simulate", seq=s["seq"], batch=batch, output="After"
                        )
                        p = s["placement"]
                        g = p["structure"]
                        assert (
                            p["dynamicContacts"] and not (Path(tmp) / "After").exists()
                        )
                        await until("state.seq==" + str(s["seq"]))
                        await shot(mode + "Preview")
                        if mode in ("panel", "strong"):
                            if feedback:
                                assert (
                                    g["Stand"]["reason"] == "retained"
                                    and len(p["removed"]) == 7
                                )
                                peak = g["Stand"]["peakImpulse"]
                                seed = p["seed"]
                            else:
                                assert p["removed"] == ["WestPanel"]
                            s = await call("cancel", seq=s["seq"])
                            await until("!state.placement")
                    for i, (name, reason) in enumerate(
                        zip(
                            ["CenterPost", "WestPost", "FrontBeam", "MidRoof"],
                            ["impact", "overload", "unsupported", "tipping"],
                        )
                    ):
                        assert g[name]["tick"] == i * 18 and g[name]["reason"] == reason
                    assert g["WestPost"]["baseline"] < 320 < g["WestPost"]["load"]
                    if feedback:
                        stand = g["Stand"]
                        assert seed == p["seed"] and peak >= stand["impactLimit"]
                        assert stand["reason"] == "collision" and stand[
                            "striker"
                        ].startswith("CenterPost_")
                        assert stand["impulse"] >= stand["impactLimit"]
                        assert g["Crossbar"]["tick"] == stand["tick"] + 18
                        assert g["Awning"]["tick"] == stand["tick"] + 36
                        assert len(p["removed"]) == 10
                        assert (
                            next(
                                item
                                for item in p["bodies"]
                                if item["id"] == "Crossbar_part0"
                            )["at"][2]
                            < 14
                        )
                        print("Feedback", peak, stand)
                    else:
                        assert len(p["removed"]) == 7
                    s = await call("effect", seq=s["seq"], id="FrontBeam")
                    await until("state.seq==" + str(s["seq"]))
                    await ready()
                    await page.click("#confirm")
                    await until("state.source==='After'")
                    sys.path.insert(0, str(Path("tools").resolve()))
                    from editor import Scene
                    import placement

                    old = Scene(Path(tmp), source)
                    new = Scene(Path(tmp), "After")
                    assert set(old.nodes) - set(new.nodes) == set(p["removed"])
                    assert all(
                        old.nodes[n] == new.nodes[n]
                        for n in old.nodes
                        if n not in p["removed"]
                    )
                    assert (
                        json.loads((new.folder / "seams.json").read_bytes())["lost"]
                        == 0
                    )
                    for item in p["bodies"]:
                        assert (
                            placement.plan(new, item["id"], item["at"])[0]["fall"] == 0
                        )
                    print("Confirmed", len(p["bodies"]))
                    await browser.close()
                    return
                if "--effects" in sys.argv:
                    batch = json.loads(
                        Path("examples/harbor_effects.json").read_bytes()
                    )
                    s = await call(
                        "simulate", seq=s["seq"], batch=batch, output="After"
                    )
                    p = s["placement"]
                    assert p["removed"] == ["QuayHouse"] and len(p["bodies"]) == 31
                    assert len(p["effects"]) == 4 and p["dynamicContacts"] > 0
                    assert all(o["margin"] > 0 for o in p["bodies"])
                    assert not (Path(tmp) / "After").exists()
                    await until("!!state.placement")
                    await shot("EffectsPreview")
                    await page.locator("#effects button").nth(3).click()
                    await ready()
                    s = await call("state")
                    assert s["camera"]["target"][0] > 555
                    await shot("EffectsCargo")
                    for group in ("Stones", "House", "Timber"):
                        s = await call("effect", seq=s["seq"], id=group)
                        await until("state.seq==" + str(s["seq"]))
                        await shot("Effects" + group)
                    await page.click("#confirm")
                    await until("state.source==='After'")
                    sys.path.insert(0, str(Path("tools").resolve()))
                    from editor import Scene
                    import placement

                    scene = Scene(Path(tmp), "After")
                    assert (
                        "QuayHouse" not in scene.nodes
                        and "QuayHouse" in Scene(Path(tmp), source).nodes
                    )
                    assert (
                        json.loads((scene.folder / "seams.json").read_bytes())["lost"]
                        == 0
                    )
                    for item in p["bodies"]:
                        assert (
                            placement.plan(scene, item["id"], item["at"])[0]["fall"]
                            == 0
                        )
                    s = await call("state")
                    s = await call("locate", seq=s["seq"], id="Timber_2")
                    s = await call(
                        "move",
                        seq=s["seq"],
                        id="Timber_2",
                        at=[542, 547, 7],
                        output="Reposition",
                    )
                    assert s["source"] == "Reposition"
                    updated = Scene(Path(tmp), "Reposition")
                    assert [
                        n for n in scene.nodes if scene.nodes[n] != updated.nodes[n]
                    ] == ["Timber_2"]
                    await browser.close()
                    return
                if "--rigid" in sys.argv:
                    batch = json.loads(Path("examples/rigid_harbor.json").read_bytes())
                    s = await call(
                        "simulate", seq=s["seq"], batch=batch, output="Baked"
                    )
                    p = s["placement"]
                    assert (
                        p["backend"] == "Jolt"
                        and p["dynamicContacts"] > 0
                        and p["ticks"] <= 2400
                    )
                    assert len(p["bodies"]) == 10 and all(
                        b["margin"] > 0 for b in p["bodies"]
                    )
                    assert max(p["rotation"]) > 6 and max(p["horizontalTravel"]) > 5
                    assert not (Path(tmp) / "Baked").exists()
                    await until("!!state.placement")
                    await shot("RigidPreview")
                    await page.click("#confirm")
                    await until("state.source==='Baked'")
                    await shot("RigidBaked")
                    sys.path.insert(0, str(Path("tools").resolve()))
                    import placement
                    from editor import Scene

                    scene = Scene(Path(tmp), "Baked")
                    for body in p["bodies"]:
                        assert (
                            placement.plan(scene, body["id"], body["at"])[0]["fall"]
                            == 0
                        )
                    assert any(
                        placement.plan(scene, b["id"], b["at"])[0]["supports"][
                            0
                        ].startswith("Drop")
                        for b in p["bodies"]
                    )
                    shutil.copyfile(
                        Path(tmp) / "Baked/rigid.json", out / "RigidTrace.json"
                    )
                    s = await call("state")
                    s = await call("locate", seq=s["seq"], id="Drop8")
                    s = await call(
                        "move",
                        seq=s["seq"],
                        id="Drop8",
                        at=[239, 411, 7],
                        output="Reposition",
                    )
                    assert s["source"] == "Reposition" and s["node"]["at"] == [
                        239,
                        411,
                        7,
                    ]
                    changed = Scene(Path(tmp), "Reposition")
                    assert [
                        n for n in scene.nodes if scene.nodes[n] != changed.nodes[n]
                    ] == ["Drop8"]
                    await until("state.source==='Reposition'")
                    await shot("RigidEdited")
                    await browser.close()
                    return
                await shot("EditorHarbor")
                await page.keyboard.down("w")
                await page.wait_for_timeout(230)
                await page.keyboard.up("w")
                await ready()
                assert (await call("state"))["camera"]["eye"] != s["camera"]["eye"]
                await page.fill("#query", "signal7")
                await page.press("#query", "Enter")
                await page.locator("#choices").get_by_text("signal7", exact=True).click(
                    timeout=3500
                )
                await until("state.selected==='signal7'")
                await ready()
                prior = await call("state")
                await page.locator("#perspective").click()
                await ready()
                picked = await call("state")
                assert picked["seq"] > prior["seq"] and picked["selected"] == "signal7"
                for name in ("plan", "side"):
                    await page.locator("#" + name).click()
                    await ready()
                    new = await call("state")
                    assert new["selected"] == "signal7" and new["seq"] > picked["seq"]
                    picked = new
                await shot("EditorPick")
                r = await c.call_tool(
                    "voxelier_revision",
                    json.loads(Path("examples/atlas_east.json").read_bytes()),
                )
                assert not r.isError, str(r.content[0])[:220]
                await until("state.source==='East'")
                await page.click("#changes")
                await shot("EditorAgent")
                s = await call("frames")
                assert s["node"]["at"] == [1191, 835, 1] and s["edited"]
                stale = await c.call_tool(
                    "voxelier_editor",
                    dict(
                        action="move",
                        seq=picked["seq"],
                        id="signal7",
                        at=[1176, 832, 1],
                        output="Invalid",
                    ),
                )
                assert stale.isError and not (Path(tmp) / "Invalid").exists()
                for axis, value in zip("xyz", [1176, 832, 1]):
                    await page.fill("#" + axis, str(value))
                await page.fill("#output", "HumanMove")
                await page.click("#save")
                await until(
                    "state.source==='HumanMove'||document.querySelector('#error').textContent.length>0",
                    timeout=90000,
                )
                assert not await page.locator(
                    "#error"
                ).inner_text(), await page.locator("#error").inner_text()
                await shot("EditorHuman")
                s = await call("frames")
                assert s["source"] == "HumanMove" and s["node"]["at"] == [1176, 832, 1]
                cargo = "cargo0_266"
                s = await call("locate", seq=s["seq"], id=cargo)
                await until("state.selected==='cargo0_266'")
                await shot("GravityBefore")
                for at, reason in [
                    ([248, 391, 40], "unstable"),
                    ([245, 391, 10], "intersects"),
                ]:
                    rejected = await c.call_tool(
                        "voxelier_editor",
                        dict(
                            action="drop",
                            seq=s["seq"],
                            id=cargo,
                            copy="Stack",
                            output="CargoDrop",
                            at=at,
                        ),
                    )
                    assert rejected.isError and reason in str(rejected.content), str(
                        rejected.content
                    )[:200]
                s = await call(
                    "drop",
                    seq=s["seq"],
                    id=cargo,
                    copy="Stack",
                    output="CargoDrop",
                    at=[245, 391, 40],
                )
                p = s["placement"]
                assert (
                    p["at"] == [245, 391, 12]
                    and p["margin"] == 2.5
                    and p["contacts"] == 25
                    and p["supports"] == [cargo]
                )
                assert not (Path(tmp) / "CargoDrop").exists()
                await until("!!state.placement")
                await shot("GravityPreview")
                await page.click("#confirm")
                await until("state.source==='CargoDrop'")
                await shot("GravityStack")
                s = await call("frames")
                assert s["selected"] == "Stack" and s["node"]["at"] == p["at"]
                for axis, value in zip("xyz", [252, 391, 40]):
                    await page.fill("#" + axis, str(value))
                await page.fill("#output", "CrossTile")
                await page.click("#drop")
                await until(
                    "!!state.placement||!!document.querySelector('#error').textContent",
                    timeout=120000,
                )
                s = await call("frames")
                assert (
                    s["placement"]
                    and s["placement"]["at"] == [252, 391, 7]
                    and len(s["placement"]["supports"]) == 2
                ), await page.locator("#error").inner_text()
                sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
                from editor import Scene

                preview = Scene(next(Path(tmp).glob(".placement-*")), "CrossTile")
                side = s["stats"]["side"]
                assert (
                    preview.pick(side["camera"], set(side["visible"]), 0.5, 0.5)
                    == "Stack"
                )
                await shot("GravityCross")
                s = await call("cancel", seq=s["seq"])
                assert (
                    s["source"] == "CargoDrop"
                    and not s["placement"]
                    and not (Path(tmp) / "CrossTile").exists()
                )
                assert not list(Path(tmp).glob(".placement-*"))
                await browser.close()


asyncio.run(main())
