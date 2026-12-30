#!/usr/bin/env python3
"""Discrete-time balance simulator for 'Giant Tree' (v2 mechanics).

Simulates the full player session from bare hands -> Axe -> Runic Axe evolution ->
Beaver #1 -> Chainsaw (with Overheat + Axe-swap rhythm!) -> Beaver #2 ->
Pro Chainsaw evolution -> all 144 notches (24x6) + thin central spindle -> TIMBER!

Tests 3 player archetypes:
  1) Fast Optimal Clicker (96% active uptime, smart greedy ROI buying)
  2) Average Player       (82% active uptime, natural human buying cadence)
  3) Relaxed Casual       (68% active uptime, occasional pauses/exploring)

Target: Average session = 23–26 min; all archetypes strictly inside 20–30 min!
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

# ===========================================================================
# CORE BALANCE TABLE (single source of truth -> mirrored into Config.lua!)
# ===========================================================================

SECTORS = 24
LAYERS = 6

# Hidden HP per individual notch chunk in each depth layer (L0 bark -> L5 iron heartwood)
# Calibrated so L0 breaks in 5 bare-hand hits (3 axe hits), and every layer produces a visible
# micro-crack ("надломчик") every 3–5 hits while keeping total session at 22–25 min!
LAYER_NOTCH_HP = [5, 28, 160, 680, 2450, 7200]
LAYER_CRACK_STEPS = [2, 3, 4, 5, 6, 8]
SPINDLE_HP = 6000

# Acorns dropped per broken notch in each layer + full-ring clear bonus (24/24 sectors)
LAYER_ACORN_DROP = [1, 2, 3, 5, 8, 12]
LAYER_RING_BONUS = [6, 12, 20, 35, 55, 80]

# Bare hands
HANDS_DMG = 1.0
HANDS_RATE = 1.4

# Axe (Lv 0..8 dmg, Lv 0..6 spd -> evolves into Runic Axe `axe_rune` around min 10-12 BEFORE Chainsaw!)
AXE_UNLOCK_COST = 45
AXE_DMG_TABLE = [2, 3, 4, 6, 9, 13, 18, 25, 34]                      # Lv 0..8
AXE_DMG_COSTS = [50, 100, 190, 350, 620, 1080, 1800, 2900]
AXE_SPD_RATE = [1.45, 1.64, 1.84, 2.04, 2.25, 2.48, 2.72]            # Lv 0..6
AXE_SPD_COSTS = [65, 135, 265, 500, 920, 1650]
AXE_EVO_MULT = 1.35  # Auto-evolution to Runic Axe (axe_rune) -> 46 dmg × 2.72/s = 125 DPS!

# Chainsaw (unlocked ~min 13-14; fast overheat + slow cool forces Axe-swap; evolves into `chainsaw_pro` ~min 21-24!)
SAW_UNLOCK_COST = 8500
SAW_TICK_RATE = 5.0
SAW_TICK_DMG = [11, 14, 18, 23, 30, 39, 50, 64, 82]                  # Lv 0..8 (55 -> 410 active DPS)
SAW_DMG_COSTS = [2000, 3100, 4700, 7000, 10400, 15200, 22000, 31000]
SAW_HEAT_PER_SEC = [44.0, 36.0, 29.5, 24.4, 20.4, 17.2, 14.5]        # Lv 0..6 (2.27s -> 6.9s burst)
SAW_HEAT_COSTS = [1600, 2700, 4400, 7000, 10800, 16500]
SAW_COOL_PER_SEC = [7.0, 9.0, 11.4, 14.2, 17.5, 21.2, 25.5]          # Lv 0..6 (14.3s -> 3.9s cool)
SAW_COOL_COSTS = [1600, 2700, 4400, 7000, 10800, 16500]
SAW_EVO_MULT = 1.35  # Auto-evolution to Pro Chainsaw (chainsaw_pro) -> 111/tick = 555 active DPS!
SAW_YIELD_PER_TICK_MULT = 0.36  # Sawdust per 0.2s tick = 0.36 * charYield

# Character (paid in Sawdust/Coins)
CHAR_CARRY_TABLE = [25, 45, 80, 135, 220, 340, 520, 780, 1150, 1650, 2300]  # Lv 0..10
CHAR_CARRY_COSTS = [35, 75, 155, 310, 600, 1150, 2150, 3900, 6900, 12000]
CHAR_MOVE_SPEED = [16.0, 17.6, 19.2, 20.8, 22.4, 24.0, 25.6, 27.2, 28.8]    # studs/s, Lv 0..8
CHAR_MOVE_COSTS = [50, 110, 230, 470, 940, 1850, 3550, 6700]
CHAR_YIELD_TABLE = [1, 2, 4, 7, 12, 19, 30, 46, 70, 104, 150]               # sawdust/hit, Lv 0..10
CHAR_YIELD_COSTS = [40, 90, 195, 410, 840, 1680, 3300, 6300, 11800, 21500]

# Beavers (ALL paid in Acorns!)
BEAVER1_COST = 15        # Hire Beaver #1 (~min 3-4)
BEAVER2_COST = 150       # Expensive milestone upgrade: adds Beaver #2 (~min 14-15, max 2 total!)
BEAVER_SPEED_RATE = [0.75, 0.98, 1.24, 1.52, 1.84, 2.20, 2.60]              # bites/sec per beaver, Lv 0..6
BEAVER_BITE_DMG = [4, 7, 11, 17, 26, 39, 58]                                 # dmg/bite per beaver, Lv 0..6
BEAVER_SPEED_COSTS = [12, 22, 36, 56, 84, 122]                               # Acorns (total 332)
BEAVER_YIELD_TABLE = [4, 9, 18, 32, 56, 94, 155]                             # sawdust/bite -> direct bank
BEAVER_YIELD_COSTS = [10, 18, 30, 48, 74, 110]                               # Acorns (total 290)

SHOP_ROUND_TRIP_STUDS = 2.0 * (12.0 / 0.28)  # 12m to shop and back (~85.7 studs)
SHOP_INTERACT_BUFFER = 1.2                   # seconds for selling/buying at shop


@dataclass
class SimState:
    t: float = 0.0
    sawdust_bag: float = 0.0
    sawdust_bank: float = 0.0
    acorns: int = 0
    acorns_total: int = 0
    has_axe: bool = False
    axe_dmg_lv: int = 0
    axe_spd_lv: int = 0
    has_saw: bool = False
    saw_dmg_lv: int = 0
    saw_heat_lv: int = 0
    saw_cool_lv: int = 0
    carry_lv: int = 0
    move_lv: int = 0
    yield_lv: int = 0
    beavers: int = 0
    beaver_spd_lv: int = 0
    beaver_yld_lv: int = 0
    heat: float = 0.0
    overheated: bool = False
    # Tree grid: 24 sectors, each stores current layer index (0..6) & remaining HP of current notch
    sector_layer: List[int] = None
    sector_hp: List[float] = None
    spindle_hp: float = SPINDLE_HP
    notches_broken: int = 0
    rings_cleared: int = 0

    def __post_init__(self) -> None:
        self.sector_layer = [0] * SECTORS
        self.sector_hp = [float(LAYER_NOTCH_HP[0])] * SECTORS

    @property
    def axe_evolved(self) -> bool:
        return self.has_axe and self.axe_dmg_lv == len(AXE_DMG_COSTS) and self.axe_spd_lv == len(AXE_SPD_COSTS)

    @property
    def saw_evolved(self) -> bool:
        return (
            self.has_saw
            and self.saw_dmg_lv == len(SAW_DMG_COSTS)
            and self.saw_heat_lv == len(SAW_HEAT_COSTS)
            and self.saw_cool_lv == len(SAW_COOL_COSTS)
        )

    def axe_dps(self) -> float:
        if not self.has_axe:
            return HANDS_DMG * HANDS_RATE
        dmg = AXE_DMG_TABLE[self.axe_dmg_lv] * (AXE_EVO_MULT if self.axe_evolved else 1.0)
        return dmg * AXE_SPD_RATE[self.axe_spd_lv]

    def saw_active_dps(self) -> float:
        if not self.has_saw:
            return 0.0
        tick = SAW_TICK_DMG[self.saw_dmg_lv] * (SAW_EVO_MULT if self.saw_evolved else 1.0)
        return tick * SAW_TICK_RATE

    def beaver_dps(self) -> float:
        if self.beavers <= 0:
            return 0.0
        return self.beavers * BEAVER_SPEED_RATE[self.beaver_spd_lv] * BEAVER_BITE_DMG[self.beaver_spd_lv]

    def beaver_sawdust_per_sec(self) -> float:
        if self.beavers <= 0:
            return 0.0
        return self.beavers * BEAVER_SPEED_RATE[self.beaver_spd_lv] * BEAVER_YIELD_TABLE[self.beaver_yld_lv]

    def effective_player_dps(self) -> float:
        a = self.axe_dps()
        if not self.has_saw:
            return a
        t_hot = 100.0 / SAW_HEAT_PER_SEC[self.saw_heat_lv]
        t_cool = 100.0 / SAW_COOL_PER_SEC[self.saw_cool_lv]
        u = t_hot / (t_hot + t_cool)
        return u * self.saw_active_dps() + (1.0 - u) * a

    def effective_sawdust_per_sec(self) -> float:
        yld = CHAR_YIELD_TABLE[self.yield_lv]
        axe_rate = AXE_SPD_RATE[self.axe_spd_lv] if self.has_axe else HANDS_RATE
        if not self.has_saw:
            gross = axe_rate * yld
        else:
            t_hot = 100.0 / SAW_HEAT_PER_SEC[self.saw_heat_lv]
            t_cool = 100.0 / SAW_COOL_PER_SEC[self.saw_cool_lv]
            u = t_hot / (t_hot + t_cool)
            gross = u * (SAW_TICK_RATE * SAW_YIELD_PER_TICK_MULT * yld) + (1.0 - u) * (axe_rate * yld)
        cap = CHAR_CARRY_TABLE[self.carry_lv]
        t_fill = cap / max(gross, 1e-6)
        t_trip = SHOP_ROUND_TRIP_STUDS / CHAR_MOVE_SPEED[self.move_lv] + SHOP_INTERACT_BUFFER
        return cap / (t_fill + t_trip) + self.beaver_sawdust_per_sec()


def apply_damage(st: SimState, dmg: float, milestones: List[Tuple[float, str]]) -> bool:
    """Apply `dmg` to the lowest-layer intact sector (mimics player walking 360° around softest bark first)."""
    rem = dmg
    while rem > 1e-9:
        # Find sector with minimum current layer < LAYERS
        best_s = -1
        best_l = LAYERS
        for s in range(SECTORS):
            if st.sector_layer[s] < best_l:
                best_l = st.sector_layer[s]
                best_s = s
        if best_s == -1:
            # All 144 notches carved -> hit the central thin spindle!
            st.spindle_hp -= rem
            return st.spindle_hp <= 0.0

        take = min(rem, st.sector_hp[best_s])
        st.sector_hp[best_s] -= take
        rem -= take
        if st.sector_hp[best_s] <= 1e-9:
            broke_layer = st.sector_layer[best_s]
            st.notches_broken += 1
            drop = LAYER_ACORN_DROP[broke_layer]
            st.acorns += drop
            st.acorns_total += drop
            st.sector_layer[best_s] += 1
            if st.sector_layer[best_s] < LAYERS:
                st.sector_hp[best_s] = float(LAYER_NOTCH_HP[st.sector_layer[best_s]])
            else:
                st.sector_hp[best_s] = 0.0
            # Check full 360° ring clear!
            min_layer_now = min(st.sector_layer)
            if min_layer_now > st.rings_cleared:
                bonus = LAYER_RING_BONUS[st.rings_cleared]
                st.acorns += bonus
                st.acorns_total += bonus
                st.rings_cleared = min_layer_now
                milestones.append((st.t, f"Кольцо L{min_layer_now-1} спилено 360° (+{bonus} жёл., всего выемок {st.notches_broken}/144)"))
    return False


def try_buy_upgrades(st: SimState, milestones: List[Tuple[float, str]], smartness: float) -> None:
    """Realistic player upgrade logic: evaluates Sawdust and Acorn upgrades by value/cost."""
    # --- 1) ACORN UPGRADES (Beavers) ---
    bought = True
    while bought:
        bought = False
        if st.beavers == 0:
            if st.acorns >= BEAVER1_COST:
                st.acorns -= BEAVER1_COST
                st.beavers = 1
                milestones.append((st.t, f"Нанят Бобёр #1 ({BEAVER1_COST} жёлудей)"))
                bought = True
            break

        # Consider Beaver #2 once affordable or save for it when reasonably close
        if st.beavers == 1 and st.acorns >= BEAVER2_COST:
            st.acorns -= BEAVER2_COST
            st.beavers = 2
            milestones.append((st.t, f"Нанят Бобёр #2 ({BEAVER2_COST} жёлудей, всего 2/2!)"))
            bought = True
            continue

        # Save for Beaver #2 once speed>=3 and yield>=3!
        saving_for_b2 = (st.beavers == 1 and st.beaver_spd_lv >= 3 and st.beaver_yld_lv >= 3)
        if saving_for_b2:
            break

        opts = []
        if st.beaver_spd_lv < len(BEAVER_SPEED_COSTS):
            opts.append(("spd", BEAVER_SPEED_COSTS[st.beaver_spd_lv]))
        if st.beaver_yld_lv < len(BEAVER_YIELD_COSTS):
            opts.append(("yld", BEAVER_YIELD_COSTS[st.beaver_yld_lv]))
        opts.sort(key=lambda x: x[1])
        for kind, cost in opts:
            if st.acorns >= cost:
                st.acorns -= cost
                if kind == "spd":
                    st.beaver_spd_lv += 1
                else:
                    st.beaver_yld_lv += 1
                bought = True
                break

    # --- 2) SAWDUST UPGRADES (Tools & Character) ---
    bought = True
    while bought:
        bought = False
        # Priority 1: Unlock Axe immediately when affordable!
        if not st.has_axe:
            if st.sawdust_bank >= AXE_UNLOCK_COST:
                st.sawdust_bank -= AXE_UNLOCK_COST
                st.has_axe = True
                milestones.append((st.t, f"Куплен Топор ({AXE_UNLOCK_COST} опилок)"))
                bought = True
            else:
                # Before Axe, only buy Yield Lv1 if super cheap and helps? No, save 45 directly (~35s)!
                break
            continue

        # Priority 2: Unlock Chainsaw after Axe evolution (or once rich enough!)
        if not st.has_saw and st.axe_evolved and st.sawdust_bank >= SAW_UNLOCK_COST:
            st.sawdust_bank -= SAW_UNLOCK_COST
            st.has_saw = True
            milestones.append((st.t, f"Куплена Бензопила ({SAW_UNLOCK_COST} опилок)"))
            bought = True
            continue

        # Save for Chainsaw right after Axe evolves!
        if not st.has_saw and st.axe_evolved and st.sawdust_bank >= SAW_UNLOCK_COST * 0.35:
            break

        # Build candidate list with ROI score (relative DPS gain + relative income gain per coin)
        base_dps = st.effective_player_dps() + st.beaver_dps()
        base_inc = st.effective_sawdust_per_sec()
        candidates = []

        def score_cand(key: str, cost: int, apply_fn, undo_fn, bias: float = 1.0) -> None:
            if cost > st.sawdust_bank:
                return
            apply_fn()
            new_dps = st.effective_player_dps() + st.beaver_dps()
            new_inc = st.effective_sawdust_per_sec()
            undo_fn()
            d_dps = max(0.0, (new_dps - base_dps) / max(base_dps, 1e-6))
            d_inc = max(0.0, (new_inc - base_inc) / max(base_inc, 1e-6))
            # Balanced player weights income slightly higher early, DPS higher late
            late = st.notches_broken / 144.0
            val = (d_dps * (0.7 + 1.4 * late) + d_inc * (1.3 - 0.6 * late)) * bias
            candidates.append((val / max(cost, 1), cost, key))

        if st.axe_dmg_lv < len(AXE_DMG_COSTS):
            def a1(): st.axe_dmg_lv += 1
            def u1(): st.axe_dmg_lv -= 1
            score_cand("axe_dmg", AXE_DMG_COSTS[st.axe_dmg_lv], a1, u1, 1.15)
        if st.axe_spd_lv < len(AXE_SPD_COSTS):
            def a2(): st.axe_spd_lv += 1
            def u2(): st.axe_spd_lv -= 1
            score_cand("axe_spd", AXE_SPD_COSTS[st.axe_spd_lv], a2, u2, 1.10)
        if st.carry_lv < len(CHAR_CARRY_COSTS):
            def a3(): st.carry_lv += 1
            def u3(): st.carry_lv -= 1
            score_cand("carry", CHAR_CARRY_COSTS[st.carry_lv], a3, u3, 1.05)
        if st.move_lv < len(CHAR_MOVE_COSTS):
            def a4(): st.move_lv += 1
            def u4(): st.move_lv -= 1
            score_cand("move", CHAR_MOVE_COSTS[st.move_lv], a4, u4, 1.00)
        if st.yield_lv < len(CHAR_YIELD_COSTS):
            def a5(): st.yield_lv += 1
            def u5(): st.yield_lv -= 1
            score_cand("yield", CHAR_YIELD_COSTS[st.yield_lv], a5, u5, 1.25)
        if st.has_saw:
            if st.saw_dmg_lv < len(SAW_DMG_COSTS):
                def a6(): st.saw_dmg_lv += 1
                def u6(): st.saw_dmg_lv -= 1
                score_cand("saw_dmg", SAW_DMG_COSTS[st.saw_dmg_lv], a6, u6, 1.20)
            if st.saw_heat_lv < len(SAW_HEAT_COSTS):
                def a7(): st.saw_heat_lv += 1
                def u7(): st.saw_heat_lv -= 1
                score_cand("saw_heat", SAW_HEAT_COSTS[st.saw_heat_lv], a7, u7, 1.15)
            if st.saw_cool_lv < len(SAW_COOL_COSTS):
                def a8(): st.saw_cool_lv += 1
                def u8(): st.saw_cool_lv -= 1
                score_cand("saw_cool", SAW_COOL_COSTS[st.saw_cool_lv], a8, u8, 1.15)

        if not candidates:
            break
        candidates.sort(key=lambda x: x[0], reverse=True)
        # Casual players occasionally pick #2 instead of strictly optimal #1
        pick_idx = 0 if (smartness > 0.9 or len(candidates) == 1) else (1 if (int(st.t) % 3 == 0) else 0)
        _, cost, key = candidates[pick_idx]
        was_axe_evo = st.axe_evolved
        was_saw_evo = st.saw_evolved
        st.sawdust_bank -= cost
        if key == "axe_dmg": st.axe_dmg_lv += 1
        elif key == "axe_spd": st.axe_spd_lv += 1
        elif key == "carry": st.carry_lv += 1
        elif key == "move": st.move_lv += 1
        elif key == "yield": st.yield_lv += 1
        elif key == "saw_dmg": st.saw_dmg_lv += 1
        elif key == "saw_heat": st.saw_heat_lv += 1
        elif key == "saw_cool": st.saw_cool_lv += 1
        if not was_axe_evo and st.axe_evolved:
            milestones.append((st.t, "ЭВОЛЮЦИЯ ТОПОРА -> Рунный эльфийский топор (axe_rune, +35% урона)!"))
        if not was_saw_evo and st.saw_evolved:
            milestones.append((st.t, "ЭВОЛЮЦИЯ БЕНЗОПИЛЫ -> Про-бензопила (chainsaw_pro, +35% урона)!"))
        bought = True


def simulate(name: str, active_ratio: float, smartness: float) -> Tuple[float, SimState, List[Tuple[float, str]]]:
    st = SimState()
    milestones: List[Tuple[float, str]] = []
    dt = 0.25  # 0.25 sec simulation step
    trip_rem = 0.0
    first_notch_logged = False

    while st.t < 45 * 60:
        st.t += dt

        # Passive Beavers always chew & deliver sawdust directly to bank!
        if st.beavers > 0:
            st.sawdust_bank += st.beaver_sawdust_per_sec() * dt
            if apply_damage(st, st.beaver_dps() * dt, milestones):
                milestones.append((st.t, "ФИНАЛ! Дерево перерублено на шпильке и ПАДАЕТ!"))
                return st.t, st, milestones

        # Chainsaw cools passively whenever not actively sawing (including during shop trip or Axe chopping!)
        is_sawing = False
        if trip_rem > 0.0:
            trip_rem -= dt
            if trip_rem <= 0.0:
                st.sawdust_bank += st.sawdust_bag
                st.sawdust_bag = 0.0
                try_buy_upgrades(st, milestones, smartness)
        else:
            # Player at tree: use Chainsaw whenever ready (not overheated), else Axe/Hands!
            use_saw = st.has_saw and (not st.overheated)
            if use_saw:
                is_sawing = True
                dps = st.saw_active_dps() * active_ratio
                yld = SAW_TICK_RATE * SAW_YIELD_PER_TICK_MULT * CHAR_YIELD_TABLE[st.yield_lv] * active_ratio
                st.heat += SAW_HEAT_PER_SEC[st.saw_heat_lv] * dt * active_ratio
                if st.heat >= 100.0:
                    st.heat = 100.0
                    st.overheated = True
            else:
                dps = st.axe_dps() * active_ratio
                rate = (AXE_SPD_RATE[st.axe_spd_lv] if st.has_axe else HANDS_RATE) * active_ratio
                yld = rate * CHAR_YIELD_TABLE[st.yield_lv]

            st.sawdust_bag = min(CHAR_CARRY_TABLE[st.carry_lv], st.sawdust_bag + yld * dt)
            if apply_damage(st, dps * dt, milestones):
                milestones.append((st.t, "ФИНАЛ! Дерево перерублено на шпильке и ПАДАЕТ!"))
                return st.t, st, milestones

            if not first_notch_logged and st.notches_broken >= 1:
                first_notch_logged = True
                milestones.append((st.t, "Первая видимая выемка в коре (1/144)!"))

            # Run to shop when backpack is full OR when early bare-hands already have enough for Axe!
            need_sell = (st.sawdust_bag >= CHAR_CARRY_TABLE[st.carry_lv] - 0.01) or (
                not st.has_axe and (st.sawdust_bank + st.sawdust_bag) >= AXE_UNLOCK_COST
            )
            if need_sell:
                trip_rem = SHOP_ROUND_TRIP_STUDS / CHAR_MOVE_SPEED[st.move_lv] + SHOP_INTERACT_BUFFER

        if not is_sawing and st.heat > 0.0:
            cool = SAW_COOL_PER_SEC[st.saw_cool_lv] * (1.0 if st.overheated else 1.25)
            st.heat = max(0.0, st.heat - cool * dt)
            if st.heat <= 0.0:
                st.overheated = False

    return st.t, st, milestones


def main() -> None:
    total_hp = sum(h * SECTORS for h in LAYER_NOTCH_HP) + SPINDLE_HP
    total_acorns = sum(d * SECTORS for d in LAYER_ACORN_DROP) + sum(LAYER_RING_BONUS)
    print(f"Total hidden tree HP: {total_hp:,}  |  Total Acorns across 144 notches + 6 rings: {total_acorns}")
    print("=" * 78)
    profiles = [
        ("Оптимальный (активный клик 95%)", 0.95, 1.0),
        ("Средний игрок (активность 82%)",  0.82, 0.85),
        ("Спокойный игрок (активность 68%)", 0.68, 0.75),
    ]
    for title, act, smart in profiles:
        t_sec, st, ms = simulate(title, act, smart)
        print(f"\n>>> {title}: {t_sec/60:.2f} мин ({int(t_sec)} с)")
        print(
            f"    Финал: Axe {st.axe_dmg_lv}/{len(AXE_DMG_COSTS)} dmg, {st.axe_spd_lv}/{len(AXE_SPD_COSTS)} spd (evo={st.axe_evolved}) | "
            f"Saw {st.saw_dmg_lv}/{len(SAW_DMG_COSTS)} dmg, {st.saw_heat_lv}/{len(SAW_HEAT_COSTS)} heat, {st.saw_cool_lv}/{len(SAW_COOL_COSTS)} cool (evo={st.saw_evolved})"
        )
        print(
            f"    Перс: carry {st.carry_lv}/10, move {st.move_lv}/8, yield {st.yield_lv}/10 | "
            f"Бобры: {st.beavers}/2 (spd {st.beaver_spd_lv}/8, yld {st.beaver_yld_lv}/8, жёлудей собрано {st.acorns_total})"
        )
        for mt, msg in ms:
            print(f"      {int(mt//60):02d}:{int(mt%60):02d}  {msg}")


if __name__ == "__main__":
    main()
