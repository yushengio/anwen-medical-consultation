from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from loguru import logger
from sqlalchemy import select

from src.agents.inquiry.db_queries import load_patient_context
from src.agents.inquiry.state import PatientContext
from src.infra.database import AsyncSessionLocal
from src.modules.medical.model import Consultation, Department


@dataclass
class ConsultationCreate:
    patient_id: int | None
    session_id: str
    chief_complaint: str
    diagnosis: str | None
    department: str | None
    urgency_level: str = "normal"
    status: str = "pending_booking"
    inquiry_result: dict[str, Any] | None = None


class PostgresConsultationRepo:
    """问诊记录的 PostgreSQL 适配器；每个操作独立管理 AsyncSession。"""

    async def load_patient_context(self, patient_id: int | None) -> PatientContext:
        return await load_patient_context(patient_id)

    async def create(self, record: ConsultationCreate) -> int | None:
        try:
            async with AsyncSessionLocal() as session:
                department_id = None
                if record.department:
                    result = await session.execute(
                        select(Department.id).where(Department.name == record.department)
                    )
                    department_id = result.scalar_one_or_none()
                consultation = Consultation(
                    patient_id=record.patient_id,
                    session_id=record.session_id,
                    chief_complaint=record.chief_complaint,
                    diagnosis=record.diagnosis,
                    department_id=department_id,
                    urgency_level=record.urgency_level,
                    status=record.status,
                    inquiry_result=record.inquiry_result,
                )
                session.add(consultation)
                await session.flush()
                consultation_id = consultation.id
                await session.commit()
                return consultation_id
        except Exception as exc:
            logger.exception("问诊记录创建失败：{}", exc)
            return None

    async def update_status(
        self,
        consultation_id: int,
        status: str,
        appointment_info: dict[str, Any] | None = None,
        inquiry_result: dict[str, Any] | None = None,
    ) -> None:
        try:
            async with AsyncSessionLocal() as session:
                consultation = await session.get(Consultation, consultation_id)
                if consultation is None:
                    logger.warning("问诊记录 {} 不存在，无法更新状态", consultation_id)
                    return
                consultation.status = status
                if appointment_info is not None:
                    consultation.appointment_info = appointment_info
                if inquiry_result is not None:
                    consultation.inquiry_result = inquiry_result
                await session.commit()
        except Exception as exc:
            logger.exception("问诊记录状态更新失败：{}", exc)
