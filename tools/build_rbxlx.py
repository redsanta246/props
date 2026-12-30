#!/usr/bin/env python3
"""Build a ready-to-open Roblox Studio XML Place file (roblox/GiantTree.rbxlx)
from roblox/src/ so the user can double-click it on PC and hit Play immediately.

Includes:
  - Workspace (Ground grass plate 200x2x200 m in studs, SpawnLocation facing tree, Hero folder)
  - Lighting (warm sunset ClockTime = 17.5, GlobalShadows = true)
  - ReplicatedStorage (Config, Shared/{Format,ToolInfo,Anim}, Remotes/*, Assets/{Trees,Characters,Props})
  - ServerScriptService (Bootstrap, SaveService, TreeService, EconomyService, ChopService, BeaverService, ScatterDressing)
  - StarterPlayer/StarterPlayerScripts (ChopClient, HudClient, FeedbackClient)
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "roblox" / "src"
OUT_RBXLX = ROOT / "roblox" / "GiantTree.rbxlx"

M2S = 1.0 / 0.28  # 1 meter = 3.57142857 studs


class RefGen:
    def __init__(self) -> None:
        self.n = 0

    def next(self) -> str:
        self.n += 1
        return f"RBX{self.n:06d}"


def cdata(text: str) -> str:
    # Escape any literal ]]> inside Lua source
    safe = text.replace("]]>", "]]]]><![CDATA[>")
    return f"<![CDATA[{safe}]]>"


def item_script(ref: RefGen, cls: str, name: str, source_path: Path, indent: str = "    ") -> str:
    code = source_path.read_text(encoding="utf-8")
    return (
        f'{indent}<Item class="{cls}" referent="{ref.next()}">\n'
        f'{indent}  <Properties>\n'
        f'{indent}    <string name="Name">{escape(name)}</string>\n'
        f'{indent}    <ProtectedString name="Source">{cdata(code)}</ProtectedString>\n'
        f'{indent}  </Properties>\n'
        f'{indent}</Item>'
    )


def item_simple(ref: RefGen, cls: str, name: str, children: List[str] | None = None, indent: str = "    ") -> str:
    inner = ""
    if children:
        inner = "\n" + "\n".join(children) + f"\n{indent}"
    return (
        f'{indent}<Item class="{cls}" referent="{ref.next()}">\n'
        f'{indent}  <Properties>\n'
        f'{indent}    <string name="Name">{escape(name)}</string>\n'
        f'{indent}  </Properties>{inner}</Item>'
    )


def build_ground_part(ref: RefGen) -> str:
    sx = 200.0 * M2S
    sy = 2.0 * M2S
    sz = 200.0 * M2S
    py = -1.0 * M2S
    return f"""    <Item class="Part" referent="{ref.next()}">
      <Properties>
        <string name="Name">Ground</string>
        <bool name="Anchored">true</bool>
        <bool name="CanCollide">true</bool>
        <bool name="Locked">true</bool>
        <token name="Material">1280</token>
        <Color3uint8 name="Color3uint8">4284254791</Color3uint8>
        <Vector3 name="size">
          <X>{sx:.3f}</X><Y>{sy:.3f}</Y><Z>{sz:.3f}</Z>
        </Vector3>
        <CoordinateFrame name="CFrame">
          <X>0</X><Y>{py:.3f}</Y><Z>0</Z>
          <R00>1</R00><R01>0</R01><R02>0</R02>
          <R10>0</R10><R11>1</R11><R12>0</R12>
          <R20>0</R20><R21>0</R21><R22>1</R22>
        </CoordinateFrame>
      </Properties>
    </Item>"""


def build_spawn_location(ref: RefGen) -> str:
    pz = 11.0 * M2S
    return f"""    <Item class="SpawnLocation" referent="{ref.next()}">
      <Properties>
        <string name="Name">SpawnLocation</string>
        <bool name="Anchored">true</bool>
        <bool name="CanCollide">false</bool>
        <float name="Transparency">1</float>
        <int name="Duration">0</int>
        <Vector3 name="size">
          <X>8</X><Y>1</Y><Z>8</Z>
        </Vector3>
        <CoordinateFrame name="CFrame">
          <X>0</X><Y>0.5</Y><Z>{pz:.3f}</Z>
          <R00>1</R00><R01>0</R01><R02>0</R02>
          <R10>0</R10><R11>1</R11><R12>0</R12>
          <R20>0</R20><R21>0</R21><R22>1</R22>
        </CoordinateFrame>
      </Properties>
    </Item>"""


def build_rbxlx() -> str:
    ref = RefGen()

    # ReplicatedStorage
    rep_dir = SRC / "ReplicatedStorage"
    shared_dir = rep_dir / "Shared"

    shared_children = [
        item_script(ref, "ModuleScript", "Format", shared_dir / "Format.lua", "      "),
        item_script(ref, "ModuleScript", "ToolInfo", shared_dir / "ToolInfo.lua", "      "),
        item_script(ref, "ModuleScript", "Anim", shared_dir / "Anim.lua", "      "),
    ]
    remotes_children = [
        item_simple(ref, "RemoteEvent", rname, indent="      ")
        for rname in ("ChopRequest", "SwapToolRequest", "BuyRequest", "SellRequest", "RestartRequest", "StateUpdate", "Feedback")
    ]
    assets_children = [
        item_simple(ref, "Folder", fname, indent="      ")
        for fname in ("Trees", "Characters", "Props")
    ]

    rep_children = [
        item_script(ref, "ModuleScript", "Config", rep_dir / "Config.lua", "    "),
        item_simple(ref, "Folder", "Shared", shared_children, "    "),
        item_simple(ref, "Folder", "Remotes", remotes_children, "    "),
        item_simple(ref, "Folder", "Assets", assets_children, "    "),
    ]

    # ServerScriptService
    sss_dir = SRC / "ServerScriptService"
    sss_children = [
        item_script(ref, "ModuleScript", "SaveService", sss_dir / "SaveService.lua", "    "),
        item_script(ref, "ModuleScript", "EconomyService", sss_dir / "EconomyService.lua", "    "),
        item_script(ref, "ModuleScript", "TreeService", sss_dir / "TreeService.lua", "    "),
        item_script(ref, "ModuleScript", "ChopService", sss_dir / "ChopService.lua", "    "),
        item_script(ref, "ModuleScript", "BeaverService", sss_dir / "BeaverService.lua", "    "),
        item_script(ref, "Script", "Bootstrap", sss_dir / "Bootstrap.server.lua", "    "),
        item_script(ref, "Script", "ScatterDressing", sss_dir / "ScatterDressing.server.lua", "    "),
    ]

    # StarterPlayerScripts
    sps_dir = SRC / "StarterPlayer" / "StarterPlayerScripts"
    sps_children = [
        item_script(ref, "LocalScript", "ChopClient", sps_dir / "ChopClient.client.lua", "      "),
        item_script(ref, "LocalScript", "HudClient", sps_dir / "HudClient.client.lua", "      "),
        item_script(ref, "LocalScript", "FeedbackClient", sps_dir / "FeedbackClient.client.lua", "      "),
    ]

    # Workspace
    ws_children = [
        build_ground_part(ref),
        build_spawn_location(ref),
        item_simple(ref, "Folder", "Hero", indent="    "),
        item_simple(ref, "Folder", "EndlessForest", indent="    "),
        item_simple(ref, "Folder", "Dressing", indent="    "),
        item_simple(ref, "Folder", "Beavers", indent="    "),
    ]

    xml = f"""<roblox xmlns:xmime="http://www.w3.org/2005/05/xmlmime" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="http://www.roblox.com/roblox.xsd" version="4">
  <External>null</External>
  <External>nil</External>
  <Item class="Workspace" referent="{ref.next()}">
    <Properties>
      <string name="Name">Workspace</string>
      <bool name="StreamingEnabled">false</bool>
    </Properties>
{chr(10).join(ws_children)}
  </Item>
  <Item class="Lighting" referent="{ref.next()}">
    <Properties>
      <string name="Name">Lighting</string>
      <float name="ClockTime">17.5</float>
      <float name="Brightness">2.2</float>
      <bool name="GlobalShadows">true</bool>
    </Properties>
    <Item class="Atmosphere" referent="{ref.next()}">
      <Properties>
        <string name="Name">Atmosphere</string>
        <float name="Density">0.28</float>
        <float name="Offset">0.12</float>
        <Color3 name="Color"><R>0.804</R><G>0.573</G><B>0.400</B></Color3>
        <Color3 name="Decay"><R>0.569</R><G>0.376</G><B>0.275</B></Color3>
        <float name="Glare">0.15</float>
        <float name="Haze">1.4</float>
      </Properties>
    </Item>
  </Item>
  <Item class="ReplicatedStorage" referent="{ref.next()}">
    <Properties>
      <string name="Name">ReplicatedStorage</string>
    </Properties>
{chr(10).join(rep_children)}
  </Item>
  <Item class="ServerScriptService" referent="{ref.next()}">
    <Properties>
      <string name="Name">ServerScriptService</string>
    </Properties>
{chr(10).join(sss_children)}
  </Item>
  <Item class="StarterPlayer" referent="{ref.next()}">
    <Properties>
      <string name="Name">StarterPlayer</string>
    </Properties>
    <Item class="StarterPlayerScripts" referent="{ref.next()}">
      <Properties>
        <string name="Name">StarterPlayerScripts</string>
      </Properties>
{chr(10).join(sps_children)}
    </Item>
  </Item>
</roblox>
"""
    return xml


def main() -> int:
    xml_text = build_rbxlx()
    OUT_RBXLX.write_text(xml_text, encoding="utf-8")
    print(f"Built {OUT_RBXLX} ({len(xml_text.encode('utf-8')) / 1024.0:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
