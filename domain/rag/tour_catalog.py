"""
旅游团知识库（单一数据源）
========================
61 条旅游团数据（覆盖 35+ 城市），供以下模块复用：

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
    },
    {
        "tour_id": "CQ001",
        "tour_name": "重庆市区+武隆天坑3日游",
        "city": "重庆",
        "days": 3,
        "price": 1580.0,
        "total_seats": 40,
        "remaining_seats": 26,
        "agency": "重庆青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-25", "2026-05-01", "2026-05-09"],
        "highlights": "洪崖洞夜景+解放碑+李子坝轻轨穿楼+武隆天生三桥+仙女山，含重庆火锅和江湖菜，住解放碑商圈酒店"
    },
    {
        "tour_id": "CQ002",
        "tour_name": "长江三峡游轮4日游",
        "city": "重庆",
        "days": 4,
        "price": 2880.0,
        "total_seats": 30,
        "remaining_seats": 14,
        "agency": "世纪游轮",
        "rating": 4.8,
        "departure_dates": ["2026-04-26", "2026-05-03", "2026-05-12"],
        "highlights": "五星游轮+瞿塘峡+巫峡+西陵峡+白帝城+三峡大坝，行程轻松适合带父母，含船上三餐和岸上观光，不爬山"
    },
    {
        "tour_id": "ZJJ001",
        "tour_name": "张家界国家森林公园+天门山4日游",
        "city": "张家界",
        "days": 4,
        "price": 2480.0,
        "total_seats": 30,
        "remaining_seats": 16,
        "agency": "湖南青旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-25", "2026-05-02", "2026-05-10"],
        "highlights": "袁家界阿凡达悬浮山+天子山+金鞭溪+天门山玻璃栈道+天门洞，含百龙天梯和索道，住武陵源景区酒店"
    },
    {
        "tour_id": "ZJJ002",
        "tour_name": "张家界+凤凰古城5日游",
        "city": "张家界",
        "days": 5,
        "price": 2680.0,
        "total_seats": 30,
        "remaining_seats": 18,
        "agency": "携程旅游",
        "rating": 4.7,
        "departure_dates": ["2026-04-26", "2026-05-04"],
        "highlights": "张家界国家森林公园+天子山+天门山+凤凰古城+沱江夜景，看山看水兼顾古城，含苗家长桌宴"
    },
    {
        "tour_id": "XM001",
        "tour_name": "厦门鼓浪屿+曾厝垵3日游",
        "city": "厦门",
        "days": 3,
        "price": 1980.0,
        "total_seats": 35,
        "remaining_seats": 20,
        "agency": "福建青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-25", "2026-04-30", "2026-05-06"],
        "highlights": "鼓浪屿万国建筑+日光岩+环岛路骑行+曾厝垵+南普陀寺，品尝沙茶面、土笋冻和海鲜大排档，住海景酒店"
    },
    {
        "tour_id": "XM002",
        "tour_name": "厦门+武夷山5日游",
        "city": "厦门",
        "days": 5,
        "price": 2980.0,
        "total_seats": 25,
        "remaining_seats": 12,
        "agency": "中青旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-28", "2026-05-08"],
        "highlights": "厦门鼓浪屿+环岛路+武夷山九曲溪竹筏漂流+天游峰+大红袍茶园，含高铁票，山海联游"
    },
    {
        "tour_id": "QD001",
        "tour_name": "青岛海滨+崂山3日游",
        "city": "青岛",
        "days": 3,
        "price": 1680.0,
        "total_seats": 40,
        "remaining_seats": 24,
        "agency": "山东青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-25", "2026-05-01", "2026-05-08"],
        "highlights": "栈桥+八大关欧式建筑+五四广场+崂山仰口+青岛啤酒博物馆，喝原浆啤酒吃海鲜烧烤，住海边酒店"
    },
    {
        "tour_id": "QD002",
        "tour_name": "青岛+威海+烟台5日游",
        "city": "青岛",
        "days": 5,
        "price": 2380.0,
        "total_seats": 30,
        "remaining_seats": 16,
        "agency": "携程旅游",
        "rating": 4.6,
        "departure_dates": ["2026-04-27", "2026-05-06"],
        "highlights": "青岛栈桥+八大关+威海刘公岛+烟台蓬莱阁+养马岛，冬季可看海鸥，含胶东海鲜宴和海边民宿"
    },
    {
        "tour_id": "HRB001",
        "tour_name": "哈尔滨冰雪大世界3日游",
        "city": "哈尔滨",
        "days": 3,
        "price": 2480.0,
        "total_seats": 35,
        "remaining_seats": 20,
        "agency": "黑龙江青旅",
        "rating": 4.8,
        "departure_dates": ["2026-12-20", "2026-12-28", "2027-01-05"],
        "highlights": "冰雪大世界冰雕雪雕+中央大街+圣索菲亚教堂+松花江冰上项目，吃马迭尔冰棍和铁锅炖，住中央大街附近"
    },
    {
        "tour_id": "HRB002",
        "tour_name": "哈尔滨+雪乡+亚布力5日游",
        "city": "哈尔滨",
        "days": 5,
        "price": 3580.0,
        "total_seats": 25,
        "remaining_seats": 10,
        "agency": "马蜂窝旅行",
        "rating": 4.9,
        "departure_dates": ["2026-12-22", "2026-12-30", "2027-01-08"],
        "highlights": "哈尔滨中央大街+中国雪乡+亚布力滑雪场+雾凇长廊，住雪乡火炕民宿和温泉酒店，含滑雪装备"
    },
    {
        "tour_id": "XJ001",
        "tour_name": "乌鲁木齐+天山天池+吐鲁番5日游",
        "city": "乌鲁木齐",
        "days": 5,
        "price": 3280.0,
        "total_seats": 30,
        "remaining_seats": 18,
        "agency": "新疆青旅",
        "rating": 4.7,
        "departure_dates": ["2026-05-01", "2026-05-10", "2026-06-01"],
        "highlights": "天山天池+吐鲁番火焰山+葡萄沟+坎儿井+交河故城+国际大巴扎，品尝烤全羊和手抓饭，感受丝路风情"
    },
    {
        "tour_id": "XJ002",
        "tour_name": "北疆喀纳斯+禾木+赛里木湖8日游",
        "city": "乌鲁木齐",
        "days": 8,
        "price": 5680.0,
        "total_seats": 20,
        "remaining_seats": 8,
        "agency": "新疆国旅",
        "rating": 4.9,
        "departure_dates": ["2026-06-10", "2026-09-15", "2026-09-25"],
        "highlights": "喀纳斯湖+禾木村+白哈巴+赛里木湖+乌尔禾魔鬼城+五彩滩，秋季摄影线，住景区木屋，越野车出行"
    },
    {
        "tour_id": "XJ003",
        "tour_name": "伊犁草原+那拉提+赛里木湖7日游",
        "city": "伊宁",
        "days": 7,
        "price": 4880.0,
        "total_seats": 20,
        "remaining_seats": 9,
        "agency": "新疆青旅",
        "rating": 4.8,
        "departure_dates": ["2026-06-05", "2026-06-20", "2026-07-10"],
        "highlights": "那拉提草原+喀拉峻草原+赛里木湖+果子沟大桥+霍城薰衣草，草原骑马住哈萨克毡房，夏季避暑"
    },
    {
        "tour_id": "NMG001",
        "tour_name": "呼伦贝尔大草原+满洲里5日游",
        "city": "呼伦贝尔",
        "days": 5,
        "price": 3380.0,
        "total_seats": 25,
        "remaining_seats": 14,
        "agency": "内蒙古青旅",
        "rating": 4.8,
        "departure_dates": ["2026-06-15", "2026-07-05", "2026-07-25"],
        "highlights": "莫日格勒河+额尔古纳湿地+满洲里套娃广场+国门+草原骑马，住蒙古包看星空，吃手把肉和奶茶"
    },
    {
        "tour_id": "GZ001",
        "tour_name": "黄果树瀑布+荔波小七孔5日游",
        "city": "贵阳",
        "days": 5,
        "price": 2480.0,
        "total_seats": 30,
        "remaining_seats": 16,
        "agency": "贵州青旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-26", "2026-05-03", "2026-05-12"],
        "highlights": "黄果树大瀑布+陡坡塘+天星桥+荔波小七孔+卧龙潭，看瀑布看碧水，含布依族特色餐，住景区酒店"
    },
    {
        "tour_id": "GZ002",
        "tour_name": "西江千户苗寨+镇远古镇4日游",
        "city": "贵阳",
        "days": 4,
        "price": 1880.0,
        "total_seats": 35,
        "remaining_seats": 22,
        "agency": "途牛旅游",
        "rating": 4.6,
        "departure_dates": ["2026-04-28", "2026-05-06"],
        "highlights": "西江千户苗寨+长桌宴+苗族歌舞+镇远古镇+舞阳河+青龙洞，住苗寨观景客栈，体验少数民族风情"
    },
    {
        "tour_id": "NJ001",
        "tour_name": "南京中山陵+夫子庙+总统府3日游",
        "city": "南京",
        "days": 3,
        "price": 1480.0,
        "total_seats": 40,
        "remaining_seats": 25,
        "agency": "江苏青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-25", "2026-05-01", "2026-05-08"],
        "highlights": "中山陵+夫子庙+秦淮河画舫+总统府+南京博物院+老门东，吃鸭血粉丝汤和盐水鸭，感受六朝古都"
    },
    {
        "tour_id": "NJ002",
        "tour_name": "南京+扬州+镇江4日游",
        "city": "南京",
        "days": 4,
        "price": 1980.0,
        "total_seats": 30,
        "remaining_seats": 17,
        "agency": "中国国旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-27", "2026-05-05"],
        "highlights": "南京夫子庙+扬州瘦西湖+东关街+镇江金山寺+西津渡，体验扬州早茶和淮扬菜，全程四星酒店"
    },
    {
        "tour_id": "SZ001",
        "tour_name": "苏州园林+周庄水乡3日游",
        "city": "苏州",
        "days": 3,
        "price": 1580.0,
        "total_seats": 40,
        "remaining_seats": 24,
        "agency": "苏州青旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-25", "2026-04-30", "2026-05-06"],
        "highlights": "拙政园+留园+虎丘+平江路+周庄古镇+摇橹船，听评弹喝碧螺春，住江南园林风格酒店"
    },
    {
        "tour_id": "SZ002",
        "tour_name": "苏州+无锡+常州5日游",
        "city": "苏州",
        "days": 5,
        "price": 2580.0,
        "total_seats": 30,
        "remaining_seats": 16,
        "agency": "春秋旅游",
        "rating": 4.6,
        "departure_dates": ["2026-04-28", "2026-05-07"],
        "highlights": "苏州拙政园+无锡鼋头渚+灵山大佛+常州中华恐龙园+天宁寺，适合亲子，含太湖三白宴"
    },
    {
        "tour_id": "HS001",
        "tour_name": "黄山+宏村+西递4日游",
        "city": "黄山",
        "days": 4,
        "price": 2280.0,
        "total_seats": 30,
        "remaining_seats": 15,
        "agency": "安徽青旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-25", "2026-05-02", "2026-05-10"],
        "highlights": "黄山迎客松+光明顶+云海+宏村+西递徽派古村，看奇松怪石和徽派建筑，住山顶酒店观日出"
    },
    {
        "tour_id": "HS002",
        "tour_name": "黄山温泉+屯溪老街3日游",
        "city": "黄山",
        "days": 3,
        "price": 1780.0,
        "total_seats": 35,
        "remaining_seats": 22,
        "agency": "中青旅",
        "rating": 4.6,
        "departure_dates": ["2026-04-26", "2026-05-05"],
        "highlights": "黄山温泉+翡翠谷+屯溪老街+黎阳in巷，行程轻松适合带父母，品尝毛豆腐和臭鳜鱼，住温泉酒店"
    },
    {
        "tour_id": "CBS001",
        "tour_name": "长白山天池+魔界+温泉4日游",
        "city": "长白山",
        "days": 4,
        "price": 3280.0,
        "total_seats": 25,
        "remaining_seats": 12,
        "agency": "吉林青旅",
        "rating": 4.8,
        "departure_dates": ["2026-12-20", "2026-12-28", "2027-01-06"],
        "highlights": "长白山天池+长白瀑布+魔界雾凇漂流+火山温泉，冬天看雪泡温泉，住温泉度假酒店，含朝鲜族美食"
    },
    {
        "tour_id": "DH001",
        "tour_name": "敦煌莫高窟+鸣沙山月牙泉4日游",
        "city": "敦煌",
        "days": 4,
        "price": 3980.0,
        "total_seats": 25,
        "remaining_seats": 12,
        "agency": "甘肃国旅",
        "rating": 4.9,
        "departure_dates": ["2026-05-01", "2026-05-15", "2026-09-10"],
        "highlights": "莫高窟壁画+鸣沙山骑骆驼+月牙泉+敦煌夜市+大型实景演出，含讲解，体验大漠星空和丝路文化"
    },
    {
        "tour_id": "DH002",
        "tour_name": "敦煌+嘉峪关+张掖丹霞6日游",
        "city": "敦煌",
        "days": 6,
        "price": 5280.0,
        "total_seats": 20,
        "remaining_seats": 8,
        "agency": "甘肃青旅",
        "rating": 4.8,
        "departure_dates": ["2026-05-03", "2026-09-12"],
        "highlights": "敦煌莫高窟+鸣沙山+嘉峪关城楼+张掖七彩丹霞+玉门关+雅丹魔鬼城，河西走廊经典环线，全程舒适商务车"
    },
    {
        "tour_id": "QH001",
        "tour_name": "青海湖+茶卡盐湖+塔尔寺4日游",
        "city": "西宁",
        "days": 4,
        "price": 2280.0,
        "total_seats": 30,
        "remaining_seats": 17,
        "agency": "青海青旅",
        "rating": 4.8,
        "departure_dates": ["2026-06-01", "2026-07-01", "2026-07-20"],
        "highlights": "青海湖骑行+茶卡盐湖天空之镜+塔尔寺+环湖公路，看高原湖泊和油菜花，含藏式餐食和氧气瓶"
    },
    {
        "tour_id": "QH002",
        "tour_name": "青海湖+祁连草原+门源油菜花5日游",
        "city": "西宁",
        "days": 5,
        "price": 2680.0,
        "total_seats": 25,
        "remaining_seats": 14,
        "agency": "携程旅游",
        "rating": 4.7,
        "departure_dates": ["2026-07-01", "2026-07-15", "2026-07-25"],
        "highlights": "门源百里油菜花海+祁连山大草原+卓尔山+青海湖+金银滩草原，夏季花海草原线，住祁连县城酒店"
    },
    {
        "tour_id": "WY001",
        "tour_name": "婺源篁岭+油菜花+景德镇3日游",
        "city": "婺源",
        "days": 3,
        "price": 1380.0,
        "total_seats": 35,
        "remaining_seats": 21,
        "agency": "江西青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-20", "2026-04-27", "2026-05-05"],
        "highlights": "篁岭晒秋+江岭油菜花梯田+李坑+景德镇古窑民俗博览区+陶艺DIY，住徽派民宿，感受乡村田园"
    },
    {
        "tour_id": "FH001",
        "tour_name": "凤凰古城+芙蓉镇3日游",
        "city": "凤凰",
        "days": 3,
        "price": 1280.0,
        "total_seats": 40,
        "remaining_seats": 24,
        "agency": "湖南青旅",
        "rating": 4.6,
        "departure_dates": ["2026-04-25", "2026-05-01", "2026-05-09"],
        "highlights": "凤凰古城吊脚楼+沱江泛舟+虹桥夜景+芙蓉镇大瀑布+土司行宫，住古城临江客栈，穿苗服拍照"
    },
    {
        "tour_id": "BH001",
        "tour_name": "广西北海银滩+涠洲岛4日游",
        "city": "北海",
        "days": 4,
        "price": 2280.0,
        "total_seats": 30,
        "remaining_seats": 18,
        "agency": "广西青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-26", "2026-05-04", "2026-05-12"],
        "highlights": "北海银滩+涠洲岛火山地质公园+五彩滩+滴水丹屏+老街，海岛慢度假，吃海鲜大餐，住海景民宿"
    },
    {
        "tour_id": "QZ001",
        "tour_name": "泉州古城+蟳埔村+西街3日游",
        "city": "泉州",
        "days": 3,
        "price": 1480.0,
        "total_seats": 35,
        "remaining_seats": 22,
        "agency": "福建国旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-25", "2026-05-02", "2026-05-10"],
        "highlights": "开元寺东西塔+西街+蟳埔村簪花围+洛阳桥+清源山，体验闽南红砖古厝和非遗文化，吃面线糊和姜母鸭"
    },
    {
        "tour_id": "CS001",
        "tour_name": "长沙橘子洲+岳麓山+文和友2日游",
        "city": "长沙",
        "days": 2,
        "price": 980.0,
        "total_seats": 45,
        "remaining_seats": 30,
        "agency": "湖南青旅",
        "rating": 4.6,
        "departure_dates": ["2026-04-25", "2026-04-26", "2026-05-01", "2026-05-02"],
        "highlights": "橘子洲头+岳麓山+岳麓书院+爱晚亭+太平街+超级文和友，吃小龙虾和茶颜悦色，周末短途游"
    },
    {
        "tour_id": "WH001",
        "tour_name": "武汉黄鹤楼+东湖+户部巷3日游",
        "city": "武汉",
        "days": 3,
        "price": 1380.0,
        "total_seats": 40,
        "remaining_seats": 25,
        "agency": "湖北青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-25", "2026-05-01", "2026-05-09"],
        "highlights": "黄鹤楼+东湖樱园+湖北省博物馆+武汉大学+户部巷+江汉路，春天赏樱，吃热干面和豆皮，住江汉路商圈"
    },
    {
        "tour_id": "LY001",
        "tour_name": "洛阳龙门石窟+老君山4日游",
        "city": "洛阳",
        "days": 4,
        "price": 1980.0,
        "total_seats": 30,
        "remaining_seats": 17,
        "agency": "河南青旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-25", "2026-05-01", "2026-05-08"],
        "highlights": "龙门石窟+老君山金顶+白马寺+洛邑古城+应天门，4月可赏牡丹，穿汉服游古城，喝牛肉汤"
    },
    {
        "tour_id": "KF001",
        "tour_name": "开封清明上河园+少林寺3日游",
        "city": "开封",
        "days": 3,
        "price": 1480.0,
        "total_seats": 35,
        "remaining_seats": 22,
        "agency": "河南国旅",
        "rating": 4.6,
        "departure_dates": ["2026-04-26", "2026-05-03", "2026-05-11"],
        "highlights": "清明上河园+开封府+大相国寺+少林寺+塔林，看少林功夫表演，吃开封灌汤包和鲤鱼焙面"
    },
    {
        "tour_id": "PY001",
        "tour_name": "平遥古城+乔家大院+壶口瀑布4日游",
        "city": "平遥",
        "days": 4,
        "price": 2180.0,
        "total_seats": 30,
        "remaining_seats": 18,
        "agency": "山西青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-26", "2026-05-03", "2026-05-10"],
        "highlights": "平遥古城+日升昌票号+乔家大院+壶口瀑布+王家大院，住古城客栈，体验晋商文化和山西面食"
    },
    {
        "tour_id": "DT001",
        "tour_name": "大同云冈石窟+悬空寺+恒山3日游",
        "city": "大同",
        "days": 3,
        "price": 1680.0,
        "total_seats": 35,
        "remaining_seats": 20,
        "agency": "山西国旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-25", "2026-05-02", "2026-05-09"],
        "highlights": "云冈石窟+悬空寺+北岳恒山+应县木塔+大同古城，看北魏石窟艺术，吃刀削面和浑源凉粉"
    },
    {
        "tour_id": "DL001",
        "tour_name": "大理洱海+苍山+古城4日游",
        "city": "大理",
        "days": 4,
        "price": 1880.0,
        "total_seats": 35,
        "remaining_seats": 20,
        "agency": "云南青旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-25", "2026-05-02", "2026-05-10"],
        "highlights": "洱海生态廊道骑行+大理古城+崇圣寺三塔+喜洲古镇+双廊古镇，住洱海边海景客栈，含白族三道茶"
    },
    {
        "tour_id": "ES001",
        "tour_name": "恩施大峡谷+屏山峡谷4日游",
        "city": "恩施",
        "days": 4,
        "price": 1980.0,
        "total_seats": 30,
        "remaining_seats": 18,
        "agency": "湖北青旅",
        "rating": 4.7,
        "departure_dates": ["2026-04-26", "2026-05-04", "2026-05-12"],
        "highlights": "恩施大峡谷+七星寨+一炷香+屏山峡谷悬浮船+土家女儿城，看喀斯特峡谷奇观，吃土家摔碗酒"
    },
    {
        "tour_id": "HZ001",
        "tour_name": "杭州西湖+灵隐寺+千岛湖4日游",
        "city": "杭州",
        "days": 4,
        "price": 2380.0,
        "total_seats": 35,
        "remaining_seats": 20,
        "agency": "浙江青旅",
        "rating": 4.8,
        "departure_dates": ["2026-04-25", "2026-05-01", "2026-05-09"],
        "highlights": "西湖游船+灵隐寺飞来峰+龙井村茶园+千岛湖中心湖区，品西湖醋鱼和龙井虾仁，住西湖边酒店"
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
