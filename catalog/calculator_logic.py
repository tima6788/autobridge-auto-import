from datetime import date
from django.utils import timezone
from decimal import Decimal, ROUND_HALF_UP
from urllib.request import urlopen
import json

D = Decimal
CENT = D("0.01")

def money(value):
    return D(value).quantize(CENT, rounding=ROUND_HALF_UP)

def current_rates(settings):
    """Fetch today's NBRB rates, falling back to editable admin settings."""
    try:
        with urlopen("https://api.nbrb.by/exrates/rates?periodicity=0", timeout=3) as response:
            data = json.loads(response.read().decode("utf-8"))
        found = {row["Cur_Abbreviation"]: D(str(row["Cur_OfficialRate"])) / D(str(row["Cur_Scale"])) for row in data}
        rate_date = date.fromisoformat(next(row["Date"][:10] for row in data if row["Cur_Abbreviation"] == "USD") )
        return found["USD"], found["EUR"], rate_date, True
    except Exception:
        return D(settings.usd_byn_rate), D(settings.eur_byn_rate), settings.fallback_rate_date, False

def age_in_months(year, month, today=None):
    today = today or timezone.localdate()
    return max(0, (today.year - year) * 12 + today.month - month)

def displacement_rate(cc, rates):
    for limit, rate in rates:
        if cc <= limit:
            return D(rate)
    return D(rates[-1][1])

def customs_for_ice(customs_value_eur, cc, age_months):
    if age_months <= 36:
        bands = [
            (D("8500"), D("0.54"), D("2.5")),
            (D("16700"), D("0.48"), D("3.5")),
            (D("42300"), D("0.48"), D("5.5")),
            (D("84500"), D("0.48"), D("7.5")),
            (D("169000"), D("0.48"), D("15")),
            (None, D("0.48"), D("20")),
        ]
        for ceiling, percent, minimum_per_cc in bands:
            if ceiling is None or customs_value_eur <= ceiling:
                percent_amount = customs_value_eur * percent
                minimum_amount = D(cc) * minimum_per_cc
                return max(percent_amount, minimum_amount), {
                    "rule": "до 3 лет: max(процент от таможенной стоимости, минимум за см³)",
                    "percent": str(percent * 100), "minimum_per_cc": str(minimum_per_cc),
                    "percent_amount_eur": str(money(percent_amount)),
                    "minimum_amount_eur": str(money(minimum_amount)),
                }
    elif age_months <= 60:
        rate = displacement_rate(cc, [(1000,"1.5"),(1500,"1.7"),(1800,"2.5"),(2300,"2.7"),(3000,"3.0"),(10000,"3.6")])
        return D(cc) * rate, {"rule":"от 3 до 5 лет: ставка за см³", "per_cc":str(rate)}
    else:
        rate = displacement_rate(cc, [(1000,"3.0"),(1500,"3.2"),(1800,"3.5"),(2300,"4.8"),(3000,"5.0"),(10000,"5.7")])
        return D(cc) * rate, {"rule":"старше 5 лет: ставка за см³", "per_cc":str(rate)}

def calculate_import(settings, data):
    today = timezone.localdate()
    year, month = data["vehicle_year"], data["vehicle_month"]
    age = age_in_months(year, month, today)
    cc = data.get("engine_volume_cc") or 0
    price = data["vehicle_price_usd"]
    auction = D(settings.auction_fee_usd)
    us_delivery = D(settings.us_delivery_usd)
    ocean = D(settings.ocean_delivery_usd)
    eu_minsk = D(settings.europe_minsk_usd)
    border_logistics = us_delivery + ocean + eu_minsk
    reserve = border_logistics * D(settings.logistics_reserve_percent) / D("100")
    usd_rate, eur_rate, rate_date, is_live = current_rates(settings)
    customs_value = (price + border_logistics + reserve) * usd_rate / eur_rate
    details = {"rate_source": "Курс НБРБ" if is_live else "резервный курс из настроек сайта",
               "rate_date": rate_date.isoformat() if rate_date else "не получен", "usd_byn": str(usd_rate), "eur_byn": str(eur_rate),
               "age_label": "до 3 лет" if age <= 36 else ("от 3 до 5 лет" if age <= 60 else "старше 5 лет"),
               "border_cost_usd": str(money(border_logistics + reserve)), "engine_cc": cc}
    vat = D("0")
    if data["engine_type"] == "electric":
        if settings.ev_quota_available:
            duty = D("0")
            details["customs_rule"] = "электромобиль: квота доступна, пошлина 0%"
        else:
            duty = customs_value * D(settings.ev_duty_percent) / D("100")
            details["customs_rule"] = f"электромобиль: квота исчерпана, пошлина {settings.ev_duty_percent}%"
        if age > 60:
            vat = (customs_value + duty) * D(settings.ev_vat_percent_over5) / D("100")
            details["vat_rule"] = f"электромобиль старше 5 лет: НДС {settings.ev_vat_percent_over5}% (оценочно)"
        else:
            details["vat_rule"] = "электромобиль до 5 лет: НДС 0% по льготе"
        recycling = D(settings.recycling_ev_upto3_byn if age <= 36 else settings.recycling_ev_over3_byn)
    else:
        duty, customs_rule = customs_for_ice(customs_value, cc, age)
        details.update(customs_rule)
        recycling = D(settings.recycling_upto3_byn if age <= 36 else settings.recycling_over3_byn)
        if data["engine_type"] == "hybrid":
            details["engine_note"] = "Для гибрида льгот нет; применены ставки автомобиля с ДВС."
    clearance = D(settings.customs_clearance_byn)
    logistics_total_usd = price + auction + us_delivery + ocean + eu_minsk + reserve
    customs_byn = (duty + vat) * eur_rate
    total_byn = money(logistics_total_usd * usd_rate + customs_byn + clearance + recycling)
    total_usd = money(total_byn / usd_rate)
    customs_share = money((customs_byn + clearance + recycling) / total_byn * D("100")) if total_byn else D(0)
    details.update({"customs_share_percent": str(customs_share), "logistics_total_usd": str(money(logistics_total_usd)),
                    "total_byn": str(total_byn), "total_usd": str(total_usd)})
    explanations = [
        ("Возраст автомобиля", f"{details['age_label']} ({age} месяцев на {today:%d.%m.%Y})"),
        ("Курсы валют", f"1 USD = {usd_rate} BYN; 1 EUR = {eur_rate} BYN; {details['rate_source']}"),
        ("Таможенная стоимость", "цена лота + расходы по доставке до границы, пересчитанные в EUR"),
    ]
    if data["engine_type"] == "electric":
        explanations.append(("Правило электромобиля", details["customs_rule"]))
        explanations.append(("НДС", details["vat_rule"]))
    else:
        explanations.append(("Правило расчёта пошлины", details["rule"]))
        if "per_cc" in details:
            explanations.append(("Ставка за см³", f"{details['per_cc']} EUR/см³"))
        else:
            explanations.append(("Сравнение ставок", f"{details['percent']}% = {details['percent_amount_eur']} EUR; минимум {details['minimum_per_cc']} EUR/см³ = {details['minimum_amount_eur']} EUR. Взята большая сумма."))
        if "engine_note" in details:
            explanations.append(("Гибрид", details["engine_note"]))
    explanations.append(("Резерв логистики", f"{settings.logistics_reserve_percent}% от доставки США—Беларусь"))
    return {"age_months": age, "usd_rate": usd_rate, "eur_rate": eur_rate, "rate_date": rate_date,
            "explanations": explanations,
            "customs_value_eur": money(customs_value), "duty_eur": money(duty), "vat_eur": money(vat),
            "auction": money(auction), "us_delivery": money(us_delivery), "ocean": money(ocean),
            "eu_minsk": money(eu_minsk), "reserve": money(reserve), "clearance": money(clearance),
            "recycling": money(recycling), "total_byn": total_byn, "total_usd": total_usd,
            "share": customs_share, "details": details, "age_label": details["age_label"],
            "us_state_port": data.get("us_state_port", "")}
