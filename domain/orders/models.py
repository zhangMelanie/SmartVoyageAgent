"""订单相关的枚举与常量。"""

from enum import Enum


class OrderStatus(str, Enum):
    CREATED = "CREATED"      # 已创建，库存已锁定，等待支付
    PAID = "PAID"            # 已支付
    CANCELLED = "CANCELLED"  # 未支付取消 / 超时取消，库存已释放
    REFUNDED = "REFUNDED"    # 已支付后退款，库存已释放


class BizType(str, Enum):
    TRAIN = "train"
    FLIGHT = "flight"
    CONCERT = "concert"
    CAR_RENTAL = "car_rental"
    TOUR_GROUP = "tour_group"
    INSURANCE = "insurance"


BIZ_TYPE_LABELS = {
    BizType.TRAIN.value: "火车票",
    BizType.FLIGHT.value: "机票",
    BizType.CONCERT.value: "演出票",
    BizType.CAR_RENTAL.value: "租车",
    BizType.TOUR_GROUP.value: "旅游团",
    BizType.INSURANCE.value: "保险",
}

# 每种业务下单时必须提供的参数
REQUIRED_PARAMS = {
    BizType.TRAIN.value: ("departure_date", "train_number", "seat_type"),
    BizType.FLIGHT.value: ("departure_date", "flight_number", "cabin_type"),
    BizType.CONCERT.value: ("start_date", "artist", "venue", "ticket_type"),
    BizType.CAR_RENTAL.value: ("date", "car_type"),
    BizType.TOUR_GROUP.value: ("tour_name",),
    BizType.INSURANCE.value: ("insurance_type",),
}


def normalize_biz_type(value: str) -> str:
    """接受枚举或字符串，统一成小写值。"""
    raw = value.value if isinstance(value, BizType) else str(value)
    raw = raw.strip().lower()
    if raw not in BIZ_TYPE_LABELS:
        raise ValueError(f"未知业务类型：{value}")
    return raw