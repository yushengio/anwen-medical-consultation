import pytest

from src.agents.inquiry.adapters.consultation_repo import ConsultationCreate, PostgresConsultationRepo
from src.infra.database import AsyncSessionLocal
from src.modules.medical.model import Consultation


@pytest.mark.integration
async def test_consultation_repo_loads_patient_and_updates_anonymous_record():
    repo = PostgresConsultationRepo()
    patient = await repo.load_patient_context(1)
    assert "青霉素" in patient.allergy_history
    assert "高血压" in patient.medical_history
    assert "糖尿病" in patient.medical_history

    consultation_id = await repo.create(
        ConsultationCreate(
            patient_id=None,
            session_id="integration-p2-1-anonymous",
            chief_complaint="集成测试记录",
            diagnosis="测试疾病",
            department=None,
            inquiry_result={"department": "内科"},
        )
    )
    assert consultation_id is not None
    appointment = {"appointment_id": "APTTEST00000000", "department": "内科"}
    await repo.update_status(consultation_id, "booked", appointment)

    try:
        async with AsyncSessionLocal() as session:
            record = await session.get(Consultation, consultation_id)
            assert record is not None
            assert record.patient_id is None
            assert record.status == "booked"
            assert record.appointment_info == appointment
            assert record.inquiry_result == {"department": "内科"}
    finally:
        async with AsyncSessionLocal() as session:
            record = await session.get(Consultation, consultation_id)
            if record:
                await session.delete(record)
                await session.commit()
