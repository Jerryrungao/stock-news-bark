import re
from typing import Dict, List, Tuple

HIGH_IMPACT_KEYWORDS = [
    # 国内重磅政策与宏观
    "央行", "人民银行", "降准", "降息", "LPR", "MLF", "政治局", "国务院", "国常会",
    "证监会", "发改委", "财政部", "金融监管总局", "印花税", "平准基金", "国九条",
    "社融", "CPI", "PPI", "PMI", "GDP", "进出口", "汇率", "离岸人民币",
    # 国际重磅与美联储
    "美联储", "鲍威尔", "FOMC", "加息", "降息", "非农", "通胀", "美债", "缩表",
    "欧央行", "日本央行", "特朗普", "白宫", "关税", "贸易战", "制裁", "出口管制",
    "Federal Reserve", "Fed ", "Powell", "FOMC", "CPI", "NFP", "Tariff", "Rate Cut", "Rate Hike",
    # 市场剧烈波动与地缘
    "突发", "重磅", "熔断", "暴涨", "暴跌", "闪崩", "涨停潮", "跌停潮", "历史新高",
    "停火", "战争", "袭击", "OPEC", "原油暴涨", "原油暴跌", "黄金创新高",
    "Breaking", "Plunge", "Surge", "Record High", "Sanctions",
]

MEDIUM_IMPACT_KEYWORDS = [
    "财报", "业绩", "净利润", "营收", "预告", "回购", "增持", "减持", "并购", "重组", "IPO",
    "芯片", "半导体", "人工智能", "AI", "算力", "光模块", "机器人", "新能源", "固态电池",
    "低空经济", "医药", "创新药", "消费", "地产", "房地产", "汽车", "光伏", "锂电",
    "英伟达", "苹果", "微软", "谷歌", "特斯拉", "亚马逊", "Meta", "OpenAI", "台积电",
    "腾讯", "阿里", "美团", "小米", "比亚迪", "宁德时代", "茅台", "华为", "中芯国际",
    "纳斯达克", "标普", "道指", "恒生", "沪指", "深成指", "创业板", "科创板", "北向资金",
    "NVIDIA", "Apple", "Tesla", "Microsoft", "Google", "Amazon", "Earnings", "Guidance",
]

BULLISH_KEYWORDS = [
    "利好", "降准", "降息", "增持", "回购", "超预期", "大涨", "暴涨", "飙升", "涨停",
    "新高", "突破", "净流入", "盈利增长", "扭亏为盈", "批准", "获批", "刺激", "扶持",
    "补贴", "放宽", "复苏", "反弹", "上调评级", "买入评级", "停火", "达成协议",
    "beat", "beats", "surge", "rally", "upgrade", "record high", "stimulus", "growth",
]

BEARISH_KEYWORDS = [
    "利空", "加息", "减持", "不及预期", "大跌", "暴跌", "闪崩", "跌停", "下挫", "重挫",
    "新低", "亏损", "立案调查", "违规", "处罚", "制裁", "关税", "限制出口", "禁令",
    "退市", "违约", "暴雷", "下调评级", "裁员", "衰退", "通胀反弹", "冲突升级",
    "miss", "misses", "plunge", "slump", "downgrade", "recession", "lawsuit", "probe", "ban",
]

US_KEYWORDS = [
    "美股", "美联储", "鲍威尔", "纳指", "纳斯达克", "标普", "道指", "华尔街", "美债",
    "白宫", "特朗普", "英伟达", "特斯拉", "苹果", "微软", "谷歌", "亚马逊", "Meta", "OpenAI",
    "US ", "U.S.", "Wall Street", "Nasdaq", "S&P 500", "Dow ", "Fed", "Treasury", "NVIDIA",
]

HK_KEYWORDS = [
    "港股", "恒生", "恒指", "恒科", "港交所", "南向资金", "香港", "腾讯", "阿里巴巴",
    "美团", "京东", "小米", "快手", "网易", "百度", "Hong Kong", "Hang Seng",
]

CN_KEYWORDS = [
    "A股", "沪指", "上证", "深证", "深成指", "创业板", "科创板", "北交所", "北向资金",
    "证监会", "央行", "人民银行", "国务院", "发改委", "财政部", "统计局", "工信部",
    "人民币", "茅台", "宁德时代", "比亚迪", "中芯国际", "华为", "两市", "主力资金",
    "涨停", "跌停", "国债", "LPR", "MLF", "China", "PBOC", "CSI 300",
]


def _contains_any(text_lower: str, keywords: List[str]) -> bool:
    for kw in keywords:
        if kw.lower() in text_lower:
            return True
    return False


def classify_news(
    title: str,
    content: str,
    source_id: str,
    native_importance: str = "normal",
    user_keywords: List[str] = None,
) -> Dict[str, object]:
    combined = f"{title} {content}"
    text_lower = combined.lower()

    # 1. Market classification
    if source_id in ("cnbc", "yahoo"):
        if _contains_any(text_lower, CN_KEYWORDS):
            market = "CN"
        elif _contains_any(text_lower, HK_KEYWORDS):
            market = "HK"
        elif _contains_any(text_lower, US_KEYWORDS):
            market = "US"
        else:
            market = "GLOBAL"
    else:
        cn_hit = _contains_any(text_lower, CN_KEYWORDS)
        hk_hit = _contains_any(text_lower, HK_KEYWORDS)
        us_hit = _contains_any(text_lower, US_KEYWORDS)
        if hk_hit and not cn_hit:
            market = "HK"
        elif us_hit and not cn_hit:
            market = "US"
        elif cn_hit:
            market = "CN"
        else:
            market = "GLOBAL"

    # 2. User custom keyword matches
    matched_keywords: List[str] = []
    if user_keywords:
        for kw in user_keywords:
            kw_clean = kw.strip()
            if kw_clean and kw_clean.lower() in text_lower:
                matched_keywords.append(kw_clean)

    # 3. Importance scoring
    importance = native_importance if native_importance in ("high", "medium", "normal") else "normal"
    if importance != "high":
        if _contains_any(text_lower, HIGH_IMPACT_KEYWORDS):
            importance = "high"
        elif importance == "normal" and _contains_any(text_lower, MEDIUM_IMPACT_KEYWORDS):
            importance = "medium"

    # 4. Sentiment scoring
    bull_score = sum(1 for kw in BULLISH_KEYWORDS if kw.lower() in text_lower)
    bear_score = sum(1 for kw in BEARISH_KEYWORDS if kw.lower() in text_lower)
    if bull_score > bear_score and bull_score >= 1:
        sentiment = "bullish"
    elif bear_score > bull_score and bear_score >= 1:
        sentiment = "bearish"
    else:
        sentiment = "neutral"

    return {
        "market": market,
        "importance": importance,
        "sentiment": sentiment,
        "matched_keywords": matched_keywords,
    }


def clean_html(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text
