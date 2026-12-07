import random

CARD_TYPES = {
    "strike": {"name": "斬擊", "cost": 1, "dmg": 4, "self_dmg": 0, "block": 0, "draw": 0, "gain_energy": 0,"pierce": False},
    "heavy":  {"name": "重斬", "cost": 1, "dmg": 7, "self_dmg": 2, "block": 0, "draw": 0, "gain_energy": 0,"pierce": False},
    "pierce": {"name": "穿刺", "cost": 1, "dmg": 3, "self_dmg": 0, "block": 0, "draw": 1, "gain_energy": 0,"pierce": True},
    "guard":  {"name": "護盾", "cost": 1, "dmg": 0, "self_dmg": 0, "block": 4, "draw": 0, "gain_energy": 0,"pierce": False},
    "draw2":  {"name": "抽牌", "cost": 1, "dmg": 0, "self_dmg": 0, "block": 0, "draw": 2, "gain_energy": 0,"pierce": False},
    "surge":  {"name": "充能", "cost": 0, "dmg": 0, "self_dmg": 0, "block": 0, "draw": 0, "gain_energy": 1,"pierce": False},
}

MAX_ENERGY = 2  # 每回合基礎能量改為 2

def make_deck():
    # 牌組共 24 張
    deck = (
        ["strike"] * 6
        + ["heavy"] * 4
        + ["guard"] * 5
        + ["pierce"] * 4
        + ["draw2"] * 3
        + ["surge"] * 2
    )
    random.shuffle(deck)
    return deck

def new_state():
    p_deck, e_deck = make_deck(), make_deck()
    state = {
        "turn": 1,
        "player": {"hp": 40, "block": 0, "energy": MAX_ENERGY, "deck": p_deck, "hand": []},
        "enemy":  {"hp": 40, "block": 0, "energy": MAX_ENERGY, "deck": e_deck, "hand": []},
        "last_msg": "",
    }
    draw_cards(state["player"], 5)
    draw_cards(state["enemy"], 5)
    return state

def draw_cards(actor, n, max_hand=6):
    for _ in range(n):
        if len(actor["hand"]) >= max_hand:
            break
        if not actor["deck"]:
            actor["deck"] = make_deck()
        actor["hand"].append(actor["deck"].pop())

def apply_damage(target, dmg, pierce=False):
    # pierce=True 時無視護盾，直接扣血
    if pierce or target["block"] <= 0:
        target["hp"] -= dmg
        return 0, dmg

    absorbed = min(target["block"], dmg)
    target["block"] -= absorbed
    hp_dmg = dmg - absorbed
    target["hp"] -= hp_dmg
    return absorbed, hp_dmg

def play_card(user, target, card_idx):
    card_id = user["hand"][card_idx]
    card = CARD_TYPES[card_id]
    if user["energy"] < card["cost"]:
        return False, "能量不足！"

    user["energy"] -= card["cost"]
    user["hand"].pop(card_idx)

    msg = f"打出【{card['name']}】"
    if card["dmg"] > 0:
        absorbed, hp_dmg = apply_damage(target, card["dmg"], pierce=card.get("pierce", False))
        if card.get("pierce"):
            msg += f" -> 無視護盾，直接造成 {hp_dmg} 點傷害！"
        elif absorbed > 0 and hp_dmg == 0:
            msg += f" -> 傷害被護盾完全吸收（剩餘護盾 {target['block']}）！"
        elif absorbed > 0:
            msg += f" -> 護盾吸收 {absorbed} 點，貫穿造成 {hp_dmg} 點傷害！"
        else:
            msg += f" -> 造成 {hp_dmg} 點傷害！"
    if card.get("self_dmg", 0) > 0:
        absorbed, hp_dmg = apply_damage(user, card["self_dmg"], pierce=False)
        if absorbed > 0 and hp_dmg == 0:
            msg += f"（自損 {card['self_dmg']} 點被自己的護盾完全吸收！）"
        elif absorbed > 0:
            msg += f"（自損被護盾擋掉 {absorbed} 點，仍扣 {hp_dmg} 滴血！）"
        else:
            msg += f"（代價：自損 {hp_dmg} 點生命！）"
    if card["block"] > 0:
        user["block"] += card["block"]
        msg += f" -> 獲得 {card['block']} 點護盾（目前 {user['block']} 點）"
    if card["gain_energy"] > 0:
        user["energy"] += card["gain_energy"]
    if card["draw"] > 0:
        draw_cards(user, card["draw"])
    return True, msg

# --- AI 策略區 ---
def ai_random_move(ai, opp):
    playable = [i for i, cid in enumerate(ai["hand"]) if CARD_TYPES[cid]["cost"] <= ai["energy"]]
    return random.choice(playable) if playable else None

def _effective_hp_dmg(card, opp):
    """計算這張牌打在對手身上，實際會扣掉多少 HP（不含護盾吸收）"""
    dmg = card.get("dmg", 0)
    if dmg <= 0:
        return 0
    if card.get("pierce"):
        return dmg
    return max(0, dmg - opp["block"])


def ai_rule_move(ai, opp):
    playable = [i for i, cid in enumerate(ai["hand"]) if CARD_TYPES[cid]["cost"] <= ai["energy"]]
    if not playable:
        return None

    # 0. 防自爆過濾：扣掉自身護盾後仍會把自己扣死，且無法同時斬殺對手，就不打
    safe_playable = []
    for i in playable:
        c = CARD_TYPES[ai["hand"][i]]
        sd = c.get("self_dmg", 0)
        actual_self_dmg = max(0, sd - ai["block"])
        if actual_self_dmg > 0 and ai["hp"] <= actual_self_dmg:
            if _effective_hp_dmg(c, opp) < opp["hp"]:
                continue
        safe_playable.append(i)

    playable = safe_playable
    if not playable:
        return None

    # 1. 最高優先：單張直接斬殺，或「本回合能量內能打出的總傷害」足以斬殺對手，立刻全力進攻
    # 1a. 先看單張能不能直接收頭
    best_kill_idx = None
    best_kill_overkill = -1
    for i in playable:
        c = CARD_TYPES[ai["hand"][i]]
        hp_dmg = _effective_hp_dmg(c, opp)
        if hp_dmg >= opp["hp"]:
            if hp_dmg > best_kill_overkill:
                best_kill_overkill = hp_dmg
                best_kill_idx = i
    if best_kill_idx is not None:
        return best_kill_idx

    # 1b. 再算「現有能量內能打出的所有攻擊牌」加起來能不能收頭（例如兩張斬擊 4+4 >= 6）
    total_energy = ai["energy"] + sum(1 for cid in ai["hand"] if cid == "surge")
    dmg_cards = []
    for i in playable:
        c = CARD_TYPES[ai["hand"][i]]
        if c["dmg"] > 0 and c["cost"] <= total_energy:
            dmg_cards.append((c["cost"], c["dmg"], c.get("pierce", False), i))

    # 簡單估算在 total_energy 內能打出的最大總實際傷害（按每費傷害效率排序貪心挑選）
    dmg_cards.sort(key=lambda x: x[1] / max(1, x[0]), reverse=True)
    rem_energy = total_energy
    sim_block = opp["block"]
    total_hp_dmg = 0
    chosen_attacks = []
    for cost, dmg, pierce, idx in dmg_cards:
        if cost <= rem_energy:
            rem_energy -= cost
            if pierce:
                total_hp_dmg += dmg
            else:
                absorbed = min(sim_block, dmg)
                sim_block -= absorbed
                total_hp_dmg += (dmg - absorbed)
            chosen_attacks.append(idx)

    if total_hp_dmg >= opp["hp"] and chosen_attacks:
        # 若手上有充能且需要這 1 點能量才夠斬殺，先交充能；否則直接打第一張攻擊牌
        if rem_energy < 0 or sum(CARD_TYPES[ai["hand"][idx]]["cost"] for idx in chosen_attacks) > ai["energy"]:
            for i in playable:
                if ai["hand"][i] == "surge":
                    return i
        return chosen_attacks[0]

    # 2. 聰明用充能：不能只剩充能一張牌，且必須多 1 點能量真的能多打出一張牌才用
    if len(ai["hand"]) > 1:
        other_costs = [
            CARD_TYPES[cid]["cost"]
            for idx, cid in enumerate(ai["hand"])
            if ai["hand"][idx] != "surge"
        ]
        if len(other_costs) > ai["energy"] and sum(sorted(other_costs)[: ai["energy"] + 1]) <= ai["energy"] + 1:
            for i in playable:
                if ai["hand"][i] == "surge":
                    return i

    # 3. 聰明連招（先開盾再重斬）：若現在沒盾、能量 >= 2、手上同時有「格擋」和「重斬」，先開格擋吃掉 2 點自損
    hand_cids = [ai["hand"][i] for i in playable]
    if ai["block"] == 0 and ai["energy"] >= 2 and "guard" in hand_cids and "heavy" in hand_cids:
        for i in playable:
            if ai["hand"][i] == "guard":
                return i

    # 4. 血量偏低時（<= 14）且身上完全沒護盾，優先開一層格擋（4盾）保命
    if ai["hp"] <= 14 and ai["block"] == 0:
        for i in playable:
            if ai["hand"][i] == "guard":
                return i

    # 5. 對手有護盾時：優先用「穿刺」直接打血，或用「重斬」這種能打穿盾造成溢傷的牌
    if opp["block"] > 0:
        for i in playable:
            if ai["hand"][i] == "pierce":
                return i
        for i in playable:
            c = CARD_TYPES[ai["hand"][i]]
            if ai["hand"][i] == "heavy" and _effective_hp_dmg(c, opp) > 0:
                return i

    # 6. 手牌少於 3 張時考慮抽牌補資源
    if len(ai["hand"]) < 3:
        for i in playable:
            if ai["hand"][i] == "draw2":
                return i

    # 7. 一般進攻：先打「能對 HP 造成實際傷害」的攻擊牌（避免打完盾卻 0 傷白費牌）
    for pref in ["heavy", "strike", "pierce"]:
        for i in playable:
            if ai["hand"][i] == pref:
                c = CARD_TYPES[ai["hand"][i]]
                if _effective_hp_dmg(c, opp) > 0:
                    return i

    # 8. 若還沒抽牌且手牌不多，可考慮抽牌
    for i in playable:
        if ai["hand"][i] == "draw2" and len(ai["hand"]) <= 4:
            return i

    # 9. 真的沒事做且目前沒護盾，才補 1 張格擋收尾
    if ai["block"] == 0:
        for i in playable:
            if ai["hand"][i] == "guard":
                return i
            
    # 10. 如果場上只剩「打完盾會是 0 溢傷」的攻擊牌：
    #    只有當手牌很多（>= 4 張）或只剩最後 1 點能量沒別的牌可出時，才拿來拆盾；否則留著下回合用
    if len(ai["hand"]) >= 4 or len(playable) == 1:
        for pref in ["heavy", "strike"]:
            for i in playable:
                if ai["hand"][i] == pref:
                    return i

    return None

def print_status(state):
    p, e = state["player"], state["enemy"]
    print(f"\n=== 第 {state['turn']} 回合 ===")
    print(f"玩家：HP {p['hp']} | 護盾 {p['block']} 點 | 能量 {p['energy']}/{MAX_ENERGY}")
    print(f"AI  ：HP {e['hp']} | 護盾 {e['block']} 點 | 能量 {e['energy']}/{MAX_ENERGY} | 手牌數 {len(e['hand'])}")
    hand_str = []
    for i, c in enumerate(p["hand"]):
        info = CARD_TYPES[c]
        hand_str.append(f"[{i+1}] {info['name']}(費{info['cost']})")
    print("你的手牌：", "  ".join(hand_str) if hand_str else "（無）")
    if state.get("last_msg"):
        print(f"上一步結果：{state['last_msg']}")
    print("（提示：輸入 0 結束回合，輸入 ? 查看所有卡牌效果）")

def print_card_help():
    print("\n--- 【卡牌效果一覽】 ---")
    for cid, info in CARD_TYPES.items():
        if info.get("pierce"):
            desc = f"無視護盾，直接造成 {info['dmg']} 點傷害"
        elif info["dmg"] > 0:
            desc = f"造成 {info['dmg']} 點傷害"
            if info.get("self_dmg", 0) > 0:
                desc += f"（代價：自己受到 {info['self_dmg']} 點傷害，可被護盾吸收）"
        elif info["block"] > 0:
            desc = f"獲得 {info['block']} 點護盾（下回合開始時歸零）"
        elif info["draw"] > 0:
            desc = f"抽 {info['draw']} 張牌"
        elif info["gain_energy"] > 0:
            desc = f"獲得 {info['gain_energy']} 點能量"
        else:
            desc = ""
        print(f"• {info['name']}（費用 {info['cost']}）：{desc}")
    print("------------------------\n")

def run_human_game(ai_policy=ai_rule_move):
    state = new_state()
    p, e = state["player"], state["enemy"]

    while p["hp"] > 0 and e["hp"] > 0:
        # 玩家回合開始：格擋重置（若想改成格擋可保留到下回合被打掉為止，把下面這行 p["block"] = 0 刪掉即可！）
        p["block"] = 0
        p["energy"] = MAX_ENERGY
        draw_cards(p, 1)

        while p["hp"] > 0 and e["hp"] > 0:
            print_status(state)
            choice = input("輸入手牌編號出牌（0 結束回合 / ? 查看圖鑑）：").strip()
            if choice in ("?", "？"):
                print_card_help()
                continue
            if choice == "0":
                break
            if not choice.isdigit():
                state["last_msg"] = "請輸入有效的數字編號！"
                continue
            idx = int(choice) - 1
            if idx < 0 or idx >= len(p["hand"]):
                state["last_msg"] = "沒有這張手牌，請重新輸入！"
                continue

            ok, msg = play_card(p, e, idx)
            state["last_msg"] = msg

        if e["hp"] <= 0:
            break

        # AI 回合開始
        e["block"] = 0
        e["energy"] = MAX_ENERGY
        draw_cards(e, 1)

        while p["hp"] > 0 and e["hp"] > 0:
            idx = ai_policy(e, p)
            if idx is None:
                break
            ok, msg = play_card(e, p, idx)
            if ok:
                print(f"AI {msg}")
            else:
                break

        state["turn"] += 1

    print("\n--- 遊戲結束 ---")
    print("你贏了！" if p["hp"] > 0 else "AI 獲勝！")

def simulate_match(policy_a, policy_b, games=200):
    wins_a = 0
    for _ in range(games):
        state = new_state()
        a, b = state["player"], state["enemy"]
        while a["hp"] > 0 and b["hp"] > 0:
            a["block"], a["energy"] = 0, MAX_ENERGY
            draw_cards(a, 1)
            while a["hp"] > 0 and b["hp"] > 0:
                idx = policy_a(a, b)
                if idx is None or not play_card(a, b, idx)[0]:
                    break
            if b["hp"] <= 0:
                break

            b["block"], b["energy"] = 0, MAX_ENERGY
            draw_cards(b, 1)
            while a["hp"] > 0 and b["hp"] > 0:
                idx = policy_b(b, a)
                if idx is None or not play_card(b, a, idx)[0]:
                    break
            state["turn"] += 1

        if a["hp"] > 0:
            wins_a += 1
    return wins_a / games

if __name__ == "__main__":
    print("程式有順利啟動！")
    rate = simulate_match(ai_rule_move, ai_random_move, games=200)
    print(f"懂破盾的規則 AI 對 隨機 AI 勝率（200 場）：{rate:.1%}")

    # 想親自試玩新規則，把下面這行前面的 # 拿掉：
    run_human_game(ai_rule_move)