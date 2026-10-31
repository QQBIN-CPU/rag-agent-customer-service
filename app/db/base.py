"""
SQLAlchemy 2.0 声明式基类 + 通用 Mixin

所有 ORM 模型继承 Base，需要时间戳的模型继承 TimestampMixin。
BaseModel 在 TimestampMixin 基础上增加了 to_dict() 等通用方法。

【MySQL 兼容性说明】
时间字段的默认值使用 Python 层面的 default=datetime.now，
而不是数据库层面的 server_default=func.now()。
原因：MySQL 8.0 在 sql_mode 包含 NO_ZERO_DATE 且
explicit_defaults_for_timestamp=ON 时，DATETIME 类型的
DEFAULT CURRENT_TIMESTAMP 可能报 "Invalid default value" 错误。
Python 层面的默认值在所有数据库（MySQL/SQLite/PostgreSQL）中都能稳定工作。
"""
from datetime import datetime
from typing import Any, Dict

from sqlalchemy import DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """
    所有 ORM 模型的基类。

    继承这个类的类会被 SQLAlchemy 识别为数据库表模型。
    init_db() 建表时通过 Base.metadata 自动发现所有继承了 Base 的表。
    """
    pass


class TimestampMixin:
    """
    时间戳混入类（Mixin）。

    让模型自动拥有 created_at 和 updated_at 字段，不用每个模型重复写。

    用法：
        class User(Base, TimestampMixin):
            ...

    【默认值说明】
    - created_at：default=datetime.now，插入新记录时由 Python 自动填入当前时间
    - updated_at：default=datetime.now + onupdate=datetime.now，
      插入时填入当前时间，每次更新记录时自动刷新为当前时间
    - 这两个都是 Python 层面的默认值（不是数据库层面的 server_default），
      兼容 MySQL / SQLite / PostgreSQL 所有数据库
    """
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,        # Python 层面默认值，插入时自动填入
        nullable=False,
        comment="创建时间",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,        # 插入时自动填入
        onupdate=datetime.now,       # 更新时自动刷新
        nullable=False,
        comment="更新时间",
    )


class BaseModel(TimestampMixin):
    """
    增强型基类 Mixin：时间戳 + 通用方法。

    在 TimestampMixin 基础上增加：
      - to_dict(): 把模型对象转成字典（方便序列化）
      - __repr__(): 友好的打印格式

    用法：
        class User(Base, BaseModel):
            ...
    """

    def to_dict(self, exclude: set[str] | None = None) -> Dict[str, Any]:
        """
        将模型对象转换为字典。

        Args:
            exclude: 要排除的字段名集合

        Returns:
            字段名到值的映射字典
        """
        exclude = exclude or set()
        result = {}
        for column in self.__table__.columns:            #- `self.__table__`：SQLAlchemy 给每个模型对象自动挂的属性，代表这个类对应的数据库表对象
                                                        # `.columns`：这张表的所有列（比如 users 表有 id、username、email、hashed_password...）
            if column.name in exclude:
                continue
            value = getattr(self, column.name)
            # datetime 转 ISO 格式字符串，方便 JSON 序列化
            if isinstance(value, datetime):
                value = value.isoformat()
            result[column.name] = value
        return result

    def __repr__(self) -> str:
        """友好的对象打印格式，调试时方便查看。"""
        class_name = self.__class__.__name__
        # 取主键字段的值作为标识
        pk_values = []
        for pk_col in self.__table__.primary_key.columns:
            pk_values.append(f"{pk_col.name}={getattr(self, pk_col.name)}")
        pk_str = ", ".join(pk_values) if pk_values else "no-pk"
        return f"<{class_name}({pk_str})>"
