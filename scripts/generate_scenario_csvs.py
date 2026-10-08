"""Generate deterministic, cross-domain CSV fixtures for agent testing.

The project already ships a 30,000-row sales fixture.  This script creates
several deliberately different schemas so the agent must infer the domain
instead of relying on sales-specific column names.

Examples:
    python scripts/generate_scenario_csvs.py
    python scripts/generate_scenario_csvs.py --rows 8500 --output-dir data
"""

from __future__ import annotations

import argparse
import csv
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable, Sequence


DEFAULT_ROWS = 9_000
DEFAULT_SEED = 20261008


def fmt_number(value: float | int | None, digits: int = 2) -> str:
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    return f"{value:.{digits}f}"


def maybe_blank(rng: random.Random, value: object, probability: float) -> object:
    return "" if rng.random() < probability else value


def random_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def weighted_choice(rng: random.Random, values: Sequence[tuple[object, float]]) -> object:
    total = sum(weight for _, weight in values)
    point = rng.random() * total
    running = 0.0
    for value, weight in values:
        running += weight
        if point <= running:
            return value
    return values[-1][0]


def write_csv(path: Path, fieldnames: Sequence[str], rows: Iterable[dict[str, object]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})
            count += 1
    return count


def health_rows(count: int, rng: random.Random) -> Iterable[dict[str, object]]:
    departments = {
        "内科": ["呼吸道感染", "高血压", "糖尿病", "胃炎"],
        "外科": ["阑尾炎", "骨折", "胆囊炎", "软组织损伤"],
        "儿科": ["发热", "支气管炎", "腹泻", "过敏"],
        "妇产科": ["产检", "妇科炎症", "妊娠高血压", "月经失调"],
        "眼科": ["近视复查", "结膜炎", "白内障", "干眼症"],
        "皮肤科": ["湿疹", "痤疮", "荨麻疹", "真菌感染"],
        "口腔科": ["龋齿", "牙周炎", "智齿", "牙齿修复"],
        "急诊": ["外伤", "急性腹痛", "高热", "胸痛"],
    }
    doctors = {
        dept: [f"{dept[0]}医生{index}" for index in range(1, 5)]
        for dept in departments
    }
    insurance = ["职工医保", "居民医保", "商业保险", "自费"]
    results = ["好转", "稳定", "需复诊", "转院"]
    start, end = date(2024, 1, 1), date(2025, 12, 31)

    for index in range(1, count + 1):
        department = weighted_choice(
            rng,
            [
                ("内科", 25),
                ("儿科", 15),
                ("外科", 13),
                ("妇产科", 12),
                ("眼科", 10),
                ("皮肤科", 10),
                ("口腔科", 8),
                ("急诊", 7),
            ],
        )
        visit_date = random_date(rng, start, end)
        severity = weighted_choice(rng, [("轻度", 45), ("中度", 38), ("重度", 14), ("危重", 3)])
        first_visit = rng.random() < 0.62
        age = rng.randint(1, 88)
        wait = max(3, int(rng.gauss(28 if department != "急诊" else 42, 16)))
        if rng.random() < 0.018:
            wait += rng.randint(100, 260)
        consultation_minutes = max(5, int(rng.gauss(24 + (10 if severity in {"重度", "危重"} else 0), 9)))
        exam_fee = round(max(0, rng.gauss(85 if severity != "危重" else 260, 48)), 2)
        drug_fee = round(max(0, rng.gauss(120 if severity != "危重" else 420, 110)), 2)
        treatment_fee = round(max(20, rng.gauss(160 if department != "急诊" else 240, 90)), 2)
        if department == "口腔科":
            treatment_fee += rng.choice([80, 180, 420])
        total_fee = round(exam_fee + drug_fee + treatment_fee, 2)
        hospitalized = severity in {"重度", "危重"} and rng.random() < 0.62
        if department == "急诊" and rng.random() < 0.08:
            hospitalized = True
        outcome = "转院" if severity == "危重" and rng.random() < 0.22 else rng.choice(results[:3])
        follow_up = rng.randint(3, 45) if outcome == "需复诊" else None
        satisfaction = None if rng.random() < 0.035 else max(1, min(5, round(rng.gauss(4.1 if outcome != "转院" else 2.8, 0.8), 1)))
        risk = "高" if severity in {"重度", "危重"} or wait > 120 else ("中" if wait > 60 else "低")
        yield {
            "就诊ID": f"V{index:07d}",
            "患者ID": f"P{rng.randint(1, 1250):05d}",
            "就诊日期": visit_date.isoformat(),
            "年龄": maybe_blank(rng, age, 0.012),
            "性别": rng.choice(["女", "男", "其他"]),
            "地区": rng.choice(["华东", "华南", "华北", "西南", "西北"]),
            "科室": department,
            "医生": rng.choice(doctors[department]),
            "诊断类别": rng.choice(departments[department]),
            "严重程度": severity,
            "预约渠道": rng.choice(["小程序", "电话", "现场", "转诊"]),
            "是否初诊": "是" if first_visit else "否",
            "等待分钟": wait,
            "就诊分钟": consultation_minutes,
            "治疗费用": fmt_number(treatment_fee),
            "药品费用": fmt_number(drug_fee),
            "检查费用": fmt_number(exam_fee),
            "总费用": fmt_number(total_fee),
            "医保类型": rng.choice(insurance),
            "是否住院": "是" if hospitalized else "否",
            "治疗结果": outcome,
            "满意度": maybe_blank(rng, fmt_number(satisfaction, 1), 0.035),
            "复诊天数": follow_up,
            "风险标记": risk,
        }


def logistics_rows(count: int, rng: random.Random) -> Iterable[dict[str, object]]:
    warehouses = ["华东一仓", "华东二仓", "华南仓", "华北仓", "西南仓"]
    destinations = [
        ("江苏", "苏州"),
        ("浙江", "杭州"),
        ("广东", "深圳"),
        ("四川", "成都"),
        ("湖北", "武汉"),
        ("山东", "青岛"),
        ("福建", "厦门"),
        ("陕西", "西安"),
        ("辽宁", "大连"),
        ("云南", "昆明"),
    ]
    start, end = date(2024, 1, 1), date(2025, 12, 31)
    modes = [("陆运", 48), ("快递", 28), ("铁路", 12), ("航空", 8), ("冷链", 4)]
    carriers = ["安达物流", "顺捷供应链", "远途快运", "中通", "圆通", "自营车队"]
    cargo_types = ["电子产品", "服装", "食品", "医药", "家居", "工业零件", "生鲜"]
    delay_reasons = ["天气", "交通拥堵", "分拣积压", "地址异常", "车辆故障", "无延误"]

    for index in range(1, count + 1):
        ship_date = random_date(rng, start, end)
        mode = weighted_choice(rng, modes)
        promised_days = {"航空": 1, "快递": 2, "冷链": 2, "陆运": 4, "铁路": 6}[mode]
        promised_date = ship_date + timedelta(days=promised_days + rng.randint(0, 2))
        in_transit = rng.random() < 0.035
        delay = 0
        if not in_transit:
            delay = max(0, int(rng.gauss(0.9 if mode in {"航空", "快递"} else 1.6, 2.3)))
            if rng.random() < 0.02:
                delay += rng.randint(7, 25)
        actual_date = "" if in_transit else (promised_date + timedelta(days=delay)).isoformat()
        pieces = rng.randint(1, 36)
        weight = round(max(0.2, rng.lognormvariate(2.1, 0.8)), 2)
        if rng.random() < 0.01:
            weight *= rng.randint(8, 25)
        volume = round(max(0.01, weight * rng.uniform(0.003, 0.018)), 3)
        declared_value = round(max(50, rng.lognormvariate(7.2, 1.0)), 2)
        rate = {"航空": 6.2, "快递": 4.1, "冷链": 5.6, "陆运": 2.5, "铁路": 1.8}[mode]
        freight = round(max(8, weight * rate + pieces * rng.uniform(1.2, 4.8)), 2)
        fuel = round(freight * rng.uniform(0.04, 0.16), 2)
        status = "运输中" if in_transit else rng.choice(["已签收", "已签收", "已签收", "拒收", "破损"])
        damaged = 0 if status not in {"破损"} else rng.randint(1, max(1, min(pieces, 3)))
        remote = rng.random() < 0.13
        rating = None if in_transit or rng.random() < 0.08 else max(1, min(5, round(rng.gauss(4.3 - delay * 0.12, 0.7), 1)))
        yield {
            "运单ID": f"L{index:07d}",
            "订单ID": f"O{rng.randint(1, 7000):07d}",
            "发货日期": ship_date.isoformat(),
            "承诺到达日期": promised_date.isoformat(),
            "实际到达日期": actual_date,
            "发货仓": rng.choice(warehouses),
            "目的省": destinations[index % len(destinations)][0],
            "目的城市": destinations[index % len(destinations)][1],
            "运输方式": mode,
            "承运商": rng.choice(carriers),
            "客户类型": rng.choice(["个人", "中小企业", "大型企业", "电商平台"]),
            "货物类别": rng.choice(cargo_types),
            "件数": pieces,
            "重量kg": fmt_number(weight),
            "体积m3": fmt_number(volume, 3),
            "声明价值": fmt_number(declared_value),
            "运费": fmt_number(freight),
            "燃油附加费": fmt_number(fuel),
            "签收状态": status,
            "延误天数": "" if in_transit else delay,
            "延误原因": "运输中" if in_transit else (rng.choice(delay_reasons[:-1]) if delay else "无延误"),
            "破损件数": damaged,
            "客户评分": maybe_blank(rng, fmt_number(rating, 1), 0.08),
            "温度敏感": "是" if mode == "冷链" or rng.random() < 0.08 else "否",
            "是否偏远": "是" if remote else "否",
            "物流时效等级": "准时" if delay == 0 else ("轻微延误" if delay <= 2 else "严重延误"),
        }


def saas_rows(count: int, rng: random.Random) -> Iterable[dict[str, object]]:
    plan_info = {
        "基础版": (99.0, 5),
        "专业版": (299.0, 30),
        "企业版": (899.0, 250),
        "旗舰版": (2499.0, 1000),
    }
    industries = ["电商", "教育", "制造", "金融", "软件", "医疗", "零售", "物流"]
    regions = ["华东", "华南", "华北", "西南", "港澳台", "海外"]
    channels = ["官网", "销售团队", "合作伙伴", "应用市场", "活动获客"]
    start, end = date(2023, 1, 1), date(2025, 12, 31)

    for index in range(1, count + 1):
        plan = weighted_choice(rng, [("基础版", 40), ("专业版", 36), ("企业版", 19), ("旗舰版", 5)])
        base_price, seat_limit = plan_info[plan]
        company_size = weighted_choice(rng, [("微型", 24), ("小型", 37), ("中型", 28), ("大型", 11)])
        seats = rng.randint(1, 8) if plan == "基础版" else (
            rng.randint(5, 35) if plan == "专业版" else rng.randint(20, min(seat_limit, 260))
        )
        discount = rng.choice([0, 0.05, 0.1, 0.15]) if plan != "旗舰版" else rng.choice([0.1, 0.15, 0.2])
        monthly_price = round(base_price * (1 - discount), 2)
        mrr = round(seats * monthly_price, 2)
        active_users = max(1, min(seats, int(rng.gauss(seats * 0.72, max(1, seats * 0.16)))))
        logins = max(0, int(rng.gauss(active_users * 5.3, active_users * 2.2)))
        features = max(1, min(18, int(rng.gauss(7 if plan in {"企业版", "旗舰版"} else 4, 2))))
        storage = round(max(0.1, rng.lognormvariate(2.2, 1.0)), 2) * active_users
        api_calls = 0 if plan == "基础版" and rng.random() < 0.45 else max(0, int(rng.lognormvariate(6.5, 1.35)))
        tickets = max(0, int(rng.gauss(1.8 if plan != "基础版" else 1.0, 1.8)))
        response_hours = round(max(0.5, rng.gauss(9 + tickets * 1.4, 5)), 1)
        nps = None if rng.random() < 0.06 else max(-100, min(100, int(rng.gauss(42 - tickets * 5 + active_users * 0.15, 24))))
        health_score = max(0, min(100, round(45 + active_users / max(seats, 1) * 35 + (nps or 0) * 0.12 - tickets * 4 + rng.gauss(0, 8), 1)))
        churn_probability = 0.04 + (0.12 if health_score < 45 else 0) + (0.07 if tickets >= 6 else 0)
        churned = rng.random() < churn_probability
        signup_date = random_date(rng, start, end)
        churn_date = (signup_date + timedelta(days=rng.randint(45, 720))).isoformat() if churned else ""
        status = "已流失" if churned else ("暂停" if health_score < 35 and rng.random() < 0.35 else "活跃")
        churn_reason = rng.choice(["价格过高", "功能不足", "服务体验", "预算削减", "业务停止"]) if churned else ""
        yield {
            "订阅ID": f"S{index:07d}",
            "客户ID": f"C{rng.randint(1, 4200):06d}",
            "注册日期": signup_date.isoformat(),
            "地区": rng.choice(regions),
            "行业": rng.choice(industries),
            "公司规模": company_size,
            "套餐": plan,
            "销售渠道": rng.choice(channels),
            "席位数": seats,
            "月单价": fmt_number(monthly_price),
            "月经常性收入": fmt_number(mrr),
            "活跃用户数": active_users,
            "近30天登录次数": logins,
            "使用功能数": features,
            "存储GB": fmt_number(storage),
            "API调用次数": api_calls,
            "支持工单数": tickets,
            "平均响应小时": fmt_number(response_hours, 1),
            "自动续费": "是" if rng.random() < (0.78 if plan in {"企业版", "旗舰版"} else 0.58) else "否",
            "订阅状态": status,
            "是否流失": "是" if churned else "否",
            "流失日期": churn_date,
            "流失原因": churn_reason,
            "满意度NPS": maybe_blank(rng, nps, 0.06),
            "健康度": fmt_number(health_score, 1),
            "合同月数": rng.choice([1, 3, 6, 12, 24, 36]),
        }


def manufacturing_rows(count: int, rng: random.Random) -> Iterable[dict[str, object]]:
    factories = ["一厂", "二厂", "三厂"]
    lines = ["A线", "B线", "C线", "D线", "E线"]
    products = ["控制器X1", "传感器S2", "电源模块P3", "通信板C4", "执行器A5"]
    machines = [f"M-{factory[0]}-{line[0]}{index}" for factory in factories for line in lines for index in range(1, 3)]
    operators = [f"操作员{index:02d}" for index in range(1, 31)]
    defect_types = ["尺寸偏差", "焊点不良", "外观划伤", "功能失效", "材料污染", "无"]
    start, end = date(2024, 1, 1), date(2025, 12, 31)

    for index in range(1, count + 1):
        factory = rng.choice(factories)
        line = rng.choice(lines)
        product = rng.choice(products)
        shift = rng.choice(["早班", "中班", "晚班"])
        planned = rng.randint(500, 4500)
        machine = rng.choice(machines)
        temperature = rng.gauss(24.5, 2.8)
        humidity = max(25, min(82, rng.gauss(52, 10)))
        vibration = max(0.05, rng.gauss(1.8, 0.7))
        downtime = max(0, int(rng.gauss(35, 28)))
        if rng.random() < 0.018:
            downtime += rng.randint(180, 650)
            temperature += rng.choice([-8, 10])
        actual = max(0, min(planned + 300, int(planned * rng.uniform(0.82, 1.06) - downtime * 1.2)))
        defect_rate = 0.012 + (0.022 if temperature > 30 or humidity > 70 else 0) + (0.018 if downtime > 300 else 0)
        defects = min(actual, max(0, int(actual * max(0.002, rng.gauss(defect_rate, 0.009)))))
        good = actual - defects
        yield_rate = good / actual if actual else 0
        unit_cost = max(2.5, rng.gauss({"控制器X1": 38, "传感器S2": 24, "电源模块P3": 31, "通信板C4": 56, "执行器A5": 74}[product], 8))
        material = actual * unit_cost * rng.uniform(0.55, 0.73)
        labor = actual * unit_cost * rng.uniform(0.08, 0.18)
        energy = actual * rng.uniform(0.012, 0.05)
        rework = rng.randint(0, defects) if defects else 0
        quality = "合格" if yield_rate >= 0.975 and defects == 0 else ("返工" if rework else "抽检不合格")
        yield {
            "批次ID": f"B{index:07d}",
            "生产日期": random_date(rng, start, end).isoformat(),
            "工厂": factory,
            "产线": line,
            "产品型号": product,
            "设备ID": machine,
            "班次": shift,
            "操作员": rng.choice(operators),
            "计划产量": planned,
            "实际产量": actual,
            "合格数量": good,
            "缺陷数量": defects,
            "良率": fmt_number(yield_rate, 4),
            "单位成本": fmt_number(unit_cost),
            "材料成本": fmt_number(material),
            "人工成本": fmt_number(labor),
            "能耗kWh": fmt_number(energy, 1),
            "停机分钟": downtime,
            "温度C": fmt_number(temperature, 1),
            "湿度百分比": fmt_number(humidity, 1),
            "振动mm_s": maybe_blank(rng, fmt_number(vibration, 2), 0.018),
            "质检结论": quality,
            "缺陷类型": "无" if defects == 0 else rng.choice(defect_types[:-1]),
            "返工数量": rework,
            "交付状态": "已交付" if quality == "合格" and rng.random() < 0.82 else ("待返工" if quality == "返工" else "待处理"),
        }


def education_rows(count: int, rng: random.Random) -> Iterable[dict[str, object]]:
    courses = [
        ("数据结构", "计算机学院", 4),
        ("市场营销", "商学院", 3),
        ("统计学", "理学院", 4),
        ("产品设计", "设计学院", 3),
        ("组织行为学", "管理学院", 3),
        ("医学信息学", "医学院", 3),
        ("供应链管理", "商学院", 4),
        ("Python编程", "计算机学院", 4),
        ("用户体验研究", "设计学院", 3),
        ("微观经济学", "经济学院", 3),
    ]
    teachers = [f"教师{index:02d}" for index in range(1, 31)]
    start, end = date(2024, 2, 1), date(2025, 12, 1)

    for index in range(1, count + 1):
        course, college, credits = rng.choice(courses)
        total_classes = rng.choice([12, 14, 16, 18])
        attended = max(0, min(total_classes, int(rng.gauss(total_classes * 0.87, 2.0))))
        assignment_total = rng.choice([5, 6, 8, 10])
        assignment_submitted = max(0, min(assignment_total, int(rng.gauss(assignment_total * 0.86, 1.2))))
        attendance_rate = attended / total_classes
        completion_rate = assignment_submitted / assignment_total
        assignment_score = max(0, min(100, rng.gauss(72 + completion_rate * 20, 13)))
        midterm = max(0, min(100, rng.gauss(70 + attendance_rate * 18, 15)))
        final_exam = max(0, min(100, rng.gauss(72 + completion_rate * 15, 16)))
        project = max(0, min(100, rng.gauss(75 + attendance_rate * 13, 14)))
        withdrawn = rng.random() < 0.025
        if withdrawn:
            midterm = final_exam = project = None
            final_score = None
            passed = "退课"
        else:
            final_score = round(assignment_score * 0.2 + midterm * 0.25 + final_exam * 0.4 + project * 0.15, 1)
            passed = "是" if final_score >= 60 else "否"
        participation = max(0, min(100, round(rng.gauss(68 + attendance_rate * 22, 16), 1)))
        study_hours = max(0.0, rng.gauss(28 + final_score * 0.18 if final_score is not None else 15, 11))
        late = max(0, int(rng.gauss(1.3 + (1 - completion_rate) * 3, 1.6)))
        risk = "高" if withdrawn or attendance_rate < 0.65 or (final_score is not None and final_score < 55) else ("中" if attendance_rate < 0.8 or late >= 4 else "低")
        yield {
            "记录ID": f"E{index:07d}",
            "学生ID": f"ST{rng.randint(1, 1800):06d}",
            "学期": rng.choice(["2024春", "2024秋", "2025春", "2025秋"]),
            "课程": course,
            "学分": credits,
            "学院": college,
            "年级": rng.choice(["大一", "大二", "大三", "大四", "研究生"]),
            "授课教师": rng.choice(teachers),
            "上课日期": random_date(rng, start, end).isoformat(),
            "学习模式": rng.choice(["线下", "线上", "混合"]),
            "应到次数": total_classes,
            "出勤次数": attended,
            "出勤率": fmt_number(attendance_rate, 4),
            "作业提交数": assignment_submitted,
            "作业总数": assignment_total,
            "作业完成率": fmt_number(completion_rate, 4),
            "平均作业分": fmt_number(assignment_score, 1),
            "期中成绩": "" if midterm is None else fmt_number(midterm, 1),
            "期末成绩": "" if final_exam is None else fmt_number(final_exam, 1),
            "项目成绩": "" if project is None else fmt_number(project, 1),
            "最终成绩": "" if final_score is None else fmt_number(final_score, 1),
            "课堂参与度": fmt_number(participation, 1),
            "学习时长小时": fmt_number(study_hours, 1),
            "论坛发帖数": max(0, int(rng.gauss(3.5, 3.4))),
            "迟交次数": late,
            "是否通过": passed,
            "风险等级": risk,
        }


SCENARIOS = [
    (
        "sample_healthcare_visits.csv",
        [
            "就诊ID", "患者ID", "就诊日期", "年龄", "性别", "地区", "科室", "医生",
            "诊断类别", "严重程度", "预约渠道", "是否初诊", "等待分钟", "就诊分钟",
            "治疗费用", "药品费用", "检查费用", "总费用", "医保类型", "是否住院",
            "治疗结果", "满意度", "复诊天数", "风险标记",
        ],
        health_rows,
    ),
    (
        "sample_logistics_shipments.csv",
        [
            "运单ID", "订单ID", "发货日期", "承诺到达日期", "实际到达日期", "发货仓",
            "目的省", "目的城市", "运输方式", "承运商", "客户类型", "货物类别",
            "件数", "重量kg", "体积m3", "声明价值", "运费", "燃油附加费", "签收状态",
            "延误天数", "延误原因", "破损件数", "客户评分", "温度敏感", "是否偏远",
            "物流时效等级",
        ],
        logistics_rows,
    ),
    (
        "sample_saas_subscriptions.csv",
        [
            "订阅ID", "客户ID", "注册日期", "地区", "行业", "公司规模", "套餐", "销售渠道",
            "席位数", "月单价", "月经常性收入", "活跃用户数", "近30天登录次数", "使用功能数",
            "存储GB", "API调用次数", "支持工单数", "平均响应小时", "自动续费", "订阅状态",
            "是否流失", "流失日期", "流失原因", "满意度NPS", "健康度", "合同月数",
        ],
        saas_rows,
    ),
    (
        "sample_manufacturing_quality.csv",
        [
            "批次ID", "生产日期", "工厂", "产线", "产品型号", "设备ID", "班次", "操作员",
            "计划产量", "实际产量", "合格数量", "缺陷数量", "良率", "单位成本", "材料成本",
            "人工成本", "能耗kWh", "停机分钟", "温度C", "湿度百分比", "振动mm_s",
            "质检结论", "缺陷类型", "返工数量", "交付状态",
        ],
        manufacturing_rows,
    ),
    (
        "sample_education_learning.csv",
        [
            "记录ID", "学生ID", "学期", "课程", "学分", "学院", "年级", "授课教师",
            "上课日期", "学习模式", "应到次数", "出勤次数", "出勤率", "作业提交数",
            "作业总数", "作业完成率", "平均作业分", "期中成绩", "期末成绩", "项目成绩",
            "最终成绩", "课堂参与度", "学习时长小时", "论坛发帖数", "迟交次数", "是否通过",
            "风险等级",
        ],
        education_rows,
    ),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS, help="每个文件的数据行数")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="随机种子")
    parser.add_argument("--output-dir", type=Path, default=Path("data"), help="输出目录")
    args = parser.parse_args()
    if not 8_000 <= args.rows <= 10_000:
        parser.error("--rows 必须在 8000 到 10000 之间")

    total = 0
    for offset, (filename, columns, factory) in enumerate(SCENARIOS):
        count = write_csv(
            args.output_dir / filename,
            columns,
            factory(args.rows, random.Random(args.seed + offset * 1009)),
        )
        total += count
        print(f"{filename}: {count} rows, {len(columns)} columns")
    print(f"generated {len(SCENARIOS)} files, {total} data rows")


if __name__ == "__main__":
    main()
