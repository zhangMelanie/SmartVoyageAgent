"""
旅游团知识库（单一数据源）
========================
21 条旅游团数据，供以下模块复用：

- ``scripts/sql/init_tour_group_rag.py``：写入 Milvus 向量库
- ``domain/rag/retrieval.py``：BM25 / 混合检索的本地语料
- ``scripts/evaluation/rag_eval.py``：离线评测

注意：修改本文件后需要重新执行 ``scripts/sql/init_tour_group_rag.py``，
向量库才会同步。评测集里的 ``tour_id`` 也依赖这里的团号。
"""

TOUR_GROUPS = [
    {
        "tour_id": "YN001",
        "tour_name": "云南丽江大理双飞6日游",
        "city": "丽江",
        "days": 6,
        "price": 3280.0,
        "total_seats": 30,
        "remaining_seats": 12,
        "agency": "云南青旅",
        "rating": 4.8,
        "departure_dates": [
            "2026-04-25",
            "2026-05-01",
            "2026-05-10"
        ],
        "highlights": "含往返机票，全程四星酒店，玉龙雪山+大理古城+洱海环湖+束河古镇，纯玩无购物，赠送丽江千古情演出"
    },
    {
        "tour_id": "YN002",
        "tour_name": "香格里拉秘境5日游",
        "city": "丽江",
        "days": 5,
        "price": 2680.0,
        "total_seats": 25,
        "remaining_seats": 8,
        "agency": "携程旅游",
        "rating": 4.7,
        "departure_dates": [
            "2026-04-26",
            "2026-05-03"
        ],
        "highlights": "虎跳峡徒步+普达措国家公园+松赞林寺+梅里雪山日照金山，藏式特色餐食，含氧气瓶和高原保险"
    },
    {
        "tour_id": "YN003",
        "tour_name": "西双版纳热带雨林4日游",
        "city": "西双版纳",
        "days": 4,
        "price": 2180.0,
        "total_seats": 35,
        "remaining_seats": 20,
        "agency": "途牛旅游",
        "rating": 4.6,
        "departure_dates": [
            "2026-04-28",
            "2026-05-05"
        ],
        "highlights": "中科院热带植物园+野象谷+曼听公园+傣族园泼水节，住热带雨林主题酒店，含傣族特色餐"
    },
    {
        "tour_id": "YN004",
        "tour_name": "昆明石林+抚仙湖3日游",
        "city": "昆明",
        "days": 3,
        "price": 1280.0,
        "total_seats": 40,
        "remaining_seats": 25,
        "agency": "中国国旅",
        "rating": 4.5,
        "departure_dates": [
            "2026-04-25",
            "2026-04-30",
            "2026-05-08"
        ],
        "highlights": "世界自然遗产石林+抚仙湖环湖+滇池喂海鸥，含昆明市区接送，品尝过桥米线"
    },
    {
        "tour_id": "SC001",
        "tour_name": "九寨沟黄龙双飞5日游",
        "city": "成都",
        "days": 5,
        "price": 2980.0,
        "total_seats": 30,
        "remaining_seats": 10,
        "agency": "四川青旅",
        "rating": 4.9,
        "departure_dates": [
            "2026-04-25",
            "2026-05-02",
            "2026-05-15"
        ],
        "highlights": "含往返机票，九寨沟全天游览+黄龙五彩池+藏羌风情晚会，全程四星酒店，赠送氧气瓶和高原保险"
    },
    {
        "tour_id": "SC002",
        "tour_name": "稻城亚丁深度7日游",
        "city": "成都",
        "days": 7,
        "price": 3880.0,
        "total_seats": 20,
        "remaining_seats": 6,
        "agency": "马蜂窝旅行",
        "rating": 4.9,
        "departure_dates": [
            "2026-04-28",
            "2026-05-10"
        ],
        "highlights": "蓝色星球最后一片净土，稻城亚丁三神山+牛奶海+五色海+新都桥摄影天堂，越野车出行，含专业高山向导"
    },
    {
        "tour_id": "SC003",
        "tour_name": "成都美食文化3日游",
        "city": "成都",
        "days": 3,
        "price": 980.0,
        "total_seats": 45,
        "remaining_seats": 30,
        "agency": "春秋旅游",
        "rating": 4.7,
        "departure_dates": [
            "2026-04-25",
            "2026-04-26",
            "2026-04-30",
            "2026-05-01"
        ],
        "highlights": "宽窄巷子+锦里+大熊猫基地+都江堰+青城山，全程美食打卡（火锅、串串、担担面、龙抄手），含市区接送"
    },
    {
        "tour_id": "SC004",
        "tour_name": "峨眉山乐山2日游",
        "city": "成都",
        "days": 2,
        "price": 680.0,
        "total_seats": 50,
        "remaining_seats": 35,
        "agency": "携程旅游",
        "rating": 4.6,
        "departure_dates": [
            "2026-04-25",
            "2026-04-26",
            "2026-05-01",
            "2026-05-02"
        ],
        "highlights": "金顶云海+乐山大佛+峨眉山猴区，含索道票，住山顶酒店可看日出，品尝峨眉山素斋"
    },
    {
        "tour_id": "BJ001",
        "tour_name": "北京经典5日游",
        "city": "北京",
        "days": 5,
        "price": 2580.0,
        "total_seats": 35,
        "remaining_seats": 15,
        "agency": "北京国旅",
        "rating": 4.8,
        "departure_dates": [
            "2026-04-25",
            "2026-05-01",
            "2026-05-10"
        ],
        "highlights": "故宫+天安门+长城+颐和园+天坛+鸟巢水立方，含故宫讲解器，登长城，住三环内四星酒店，含全聚德烤鸭"
    },
    {
        "tour_id": "BJ002",
        "tour_name": "北京环球影城+故宫4日游",
        "city": "北京",
        "days": 4,
        "price": 3180.0,
        "total_seats": 25,
        "remaining_seats": 8,
        "agency": "中青旅",
        "rating": 4.9,
        "departure_dates": [
            "2026-04-26",
            "2026-05-03"
        ],
        "highlights": "环球影城全天通票+故宫深度讲解+恭王府+什刹海，适合亲子游，含环球影城快速通行证"
    },
    {
        "tour_id": "BJ003",
        "tour_name": "北京胡同文化体验2日游",
        "city": "北京",
        "days": 2,
        "price": 780.0,
        "total_seats": 30,
        "remaining_seats": 18,
        "agency": "马蜂窝旅行",
        "rating": 4.7,
        "departure_dates": [
            "2026-04-25",
            "2026-04-26",
            "2026-05-01"
        ],
        "highlights": "南锣鼓巷+胡同自行车游+老北京炸酱面制作体验+京剧欣赏+三里屯夜游，住胡同四合院客栈"
    },
    {
        "tour_id": "SH001",
        "tour_name": "上海迪士尼+外滩3日游",
        "city": "上海",
        "days": 3,
        "price": 2280.0,
        "total_seats": 30,
        "remaining_seats": 10,
        "agency": "上海青旅",
        "rating": 4.8,
        "departure_dates": [
            "2026-04-25",
            "2026-05-01",
            "2026-05-05"
        ],
        "highlights": "迪士尼全天畅玩含快速票+外滩夜景+豫园+东方明珠+田子坊，住迪士尼主题酒店一晚"
    },
    {
        "tour_id": "SH002",
        "tour_name": "上海+苏州+杭州5日游",
        "city": "上海",
        "days": 5,
        "price": 2980.0,
        "total_seats": 30,
        "remaining_seats": 12,
        "agency": "春秋旅游",
        "rating": 4.7,
        "departure_dates": [
            "2026-04-28",
            "2026-05-08"
        ],
        "highlights": "外滩+苏州园林+拙政园+杭州西湖+灵隐寺+乌镇水乡，含高铁票，全程四星酒店，品西湖醋鱼和松鼠桂鱼"
    },
    {
        "tour_id": "HN001",
        "tour_name": "三亚亚龙湾5日度假游",
        "city": "三亚",
        "days": 5,
        "price": 4280.0,
        "total_seats": 25,
        "remaining_seats": 8,
        "agency": "携程旅游",
        "rating": 4.9,
        "departure_dates": [
            "2026-04-25",
            "2026-05-01",
            "2026-05-15"
        ],
        "highlights": "含往返机票，亚龙湾五星级海景酒店，蜈支洲岛潜水+天涯海角+南山寺+热带天堂森林公园，海鲜大餐"
    },
    {
        "tour_id": "HN002",
        "tour_name": "海口+文昌+琼海4日游",
        "city": "海口",
        "days": 4,
        "price": 1980.0,
        "total_seats": 35,
        "remaining_seats": 22,
        "agency": "海南青旅",
        "rating": 4.5,
        "departure_dates": [
            "2026-04-26",
            "2026-05-05"
        ],
        "highlights": "骑楼老街+东郊椰林+博鳌亚洲论坛+万泉河漂流，品尝文昌鸡和海南粉，住海边民宿"
    },
    {
        "tour_id": "XZ001",
        "tour_name": "拉萨布达拉宫+纳木错7日游",
        "city": "拉萨",
        "days": 7,
        "price": 5280.0,
        "total_seats": 20,
        "remaining_seats": 5,
        "agency": "西藏青旅",
        "rating": 4.9,
        "departure_dates": [
            "2026-05-01",
            "2026-05-15"
        ],
        "highlights": "含往返机票，布达拉宫+大昭寺+八廓街+纳木错+羊卓雍措，全程供氧酒店，含高原反应保险和专业导游"
    },
    {
        "tour_id": "XZ002",
        "tour_name": "珠峰大本营10日探险游",
        "city": "拉萨",
        "days": 10,
        "price": 7880.0,
        "total_seats": 15,
        "remaining_seats": 3,
        "agency": "马蜂窝旅行",
        "rating": 5.0,
        "departure_dates": [
            "2026-05-10"
        ],
        "highlights": "珠峰大本营+绒布寺+珠峰日出+岗巴拉山口+扎什伦布寺，越野车全程，含氧气装备和高山向导，极限挑战"
    },
    {
        "tour_id": "GL001",
        "tour_name": "桂林阳朔漓江4日游",
        "city": "桂林",
        "days": 4,
        "price": 1680.0,
        "total_seats": 40,
        "remaining_seats": 25,
        "agency": "桂林国旅",
        "rating": 4.8,
        "departure_dates": [
            "2026-04-25",
            "2026-04-30",
            "2026-05-05"
        ],
        "highlights": "漓江竹筏漂流+阳朔西街+十里画廊骑行+龙脊梯田+象鼻山，含阳朔啤酒鱼，住江边民宿"
    },
    {
        "tour_id": "GL002",
        "tour_name": "桂林山水精华3日游",
        "city": "桂林",
        "days": 3,
        "price": 1180.0,
        "total_seats": 45,
        "remaining_seats": 30,
        "agency": "携程旅游",
        "rating": 4.6,
        "departure_dates": [
            "2026-04-26",
            "2026-05-01",
            "2026-05-08"
        ],
        "highlights": "漓江游船+银子岩溶洞+两江四湖夜游+独秀峰，含桂林米粉和啤酒鱼，适合短途出行"
    },
    {
        "tour_id": "XA001",
        "tour_name": "西安兵马俑+华清池3日游",
        "city": "西安",
        "days": 3,
        "price": 1380.0,
        "total_seats": 40,
        "remaining_seats": 22,
        "agency": "陕西青旅",
        "rating": 4.7,
        "departure_dates": [
            "2026-04-25",
            "2026-05-01",
            "2026-05-08"
        ],
        "highlights": "兵马俑+华清池+大雁塔+回民街+古城墙骑行+陕西历史博物馆，含肉夹馍和羊肉泡馍美食体验"
    },
    {
        "tour_id": "XA002",
        "tour_name": "西安+华山4日深度游",
        "city": "西安",
        "days": 4,
        "price": 1880.0,
        "total_seats": 30,
        "remaining_seats": 15,
        "agency": "中国国旅",
        "rating": 4.8,
        "departure_dates": [
            "2026-04-28",
            "2026-05-05"
        ],
        "highlights": "兵马俑+华山长空栈道+大雁塔北广场音乐喷泉+钟鼓楼，含华山索道和门票，住古城内特色客栈"
    }
]


def tour_embedding_text(group: dict) -> str:
    """生成用于向量化 / BM25 的文本。

    与历史实现保持一致：城市 + 团名 + 行程亮点。
    """
    return f"{group['city']} {group['tour_name']} {group['highlights']}"


def tour_rerank_text(group: dict) -> str:
    """rerank 阶段使用的更完整文本。

    额外带上天数、价格、评分，便于精排模型理解
    「三天」「预算一千」这类结构化约束。
    """
    return (
        f"{group['city']} {group['tour_name']} "
        f"{group['days']}天 价格{group['price']}元 评分{group['rating']} "
        f"{group['highlights']}"
    )
