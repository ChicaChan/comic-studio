"""Editorial examples for offline review. Never passed off as live AI results."""

# These lines are invented for dramatization, not verbatim quotes.
LINES = {
    "buffet-60cm": [
        "两大一小，刚好。",
        "我先去拿盘子！",
        "这张券得看身高。",
        "",
        "",
        "",
    ],
    "riverside-grill": ["", "这儿连炉子都有！", "", "好地方，分享一下。", "有人说像旱厕？", ""],
    "rooftop-steam": ["那儿冒烟了？", "", "我看不清，麻烦看看。", "", "是供暖水蒸气。"],
    "proposal-cardboard": ["", "", "你愿意……", "外面那个纸箱能拿走吗？", ""],
    "robot-stretcher": ["", "", "先退赛，安全要紧。", "", ""],
}

EXPRESSIONS = {
    "buffet-60cm": ["轻快", "满心期待", "微笑转为疑惑", "手指停住", "集体愣住", "安静离开"],
    "riverside-grill": ["轻松", "眼前一亮", "心满意足", "得意", "笑容凝住", "彼此对视，迟疑"],
    "rooftop-steam": ["警觉", "皱眉看清", "紧张又克制", "专注", "松了口气"],
    "proposal-cardboard": ["专心", "屏住呼吸", "期待", "认真询问", "众人停顿"],
    "robot-stretcher": ["蓄势待发", "机械步态", "操作手警觉", "专注", "静止与前进形成反差"],
}


def demo_board(event: dict) -> dict:
    panels = []
    event_id = event["id"]
    for i, beat in enumerate(event["beats"] or event["facts"]):
        view, sep, action = beat.partition("：")
        if not sep or not view or len(view) > 40 or not action:
            view, action = ("全景" if not i else "中景"), beat
        if event_id == "buffet-60cm":
            if i == 3:
                action = "家长把手机挪向门框上的黄色刻度。"
            elif i == 5:
                action = "一家人走过餐厅玻璃，里面的自助餐台依旧热闹。"
        if event_id == "riverside-grill" and i == 4:
            action = "手机不断弹出评论通知，朋友们围上来。"
        left = bool(i % 2) or (event_id == "buffet-60cm" and i == 2)
        lines = LINES.get(event_id, [])
        expressions = EXPRESSIONS.get(event_id, [])
        panels.append(
            {
                "scene": view,
                "action": action,
                "expression": expressions[i] if i < len(expressions) else "自然反应",
                "shot": view + ("，主体靠左" if left else "，主体靠右"),
                "dialogue": lines[i] if i < len(lines) else "",
                "reply": "也有人说不是。" if event_id == "riverside-grill" and i == 4 else "",
            }
        )
    return {"panels": panels}
