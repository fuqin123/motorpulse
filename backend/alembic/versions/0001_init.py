"""初始化全部表（motor_samples 为原生 SQL 分区表）

Revision ID: 0001
Revises:
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
from app.modules.series.partitions import ensure_partitions_sync

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1) 非分区表：用 ORM 元数据 create_all（排除 motor_samples）
    import app.modules  # noqa: F401
    from app.core.db import Base

    bind = op.get_bind()
    Base.metadata.create_all(
        bind,
        tables=[t for t in Base.metadata.sorted_tables if t.name != "motor_samples"],
    )

    # 2) motor_samples：按月分区的宽表（原生 SQL）
    op.execute("""
    create table if not exists motor_samples (
      slot_at     timestamptz not null,
      id          bigint generated always as identity,
      motor_id    integer not null references motors(id),
      cycle_id    bigint,
      temp        numeric(5,1),
      current_a   numeric(7,1),
      current_b   numeric(7,1),
      current_c   numeric(7,1),
      vib_x       numeric(6,2),
      vib_y       numeric(6,2),
      vib_z       numeric(6,2),
      vib_total   numeric(6,2),
      quality     smallint not null default 0,
      backfilled  boolean not null default false,
      primary key (slot_at, id),
      unique (motor_id, slot_at)
    ) partition by range (slot_at)
    """)
    op.execute("create index if not exists motor_samples_motor_slot_idx on motor_samples (motor_id, slot_at desc)")
    # 当月起的预建分区
    ensure_partitions_sync(bind, months_ahead=2)


def downgrade() -> None:
    op.execute("drop table if exists motor_samples cascade")
    import app.modules  # noqa: F401
    from app.core.db import Base

    bind = op.get_bind()
    Base.metadata.drop_all(
        bind,
        tables=[t for t in reversed(Base.metadata.sorted_tables) if t.name != "motor_samples"],
    )
