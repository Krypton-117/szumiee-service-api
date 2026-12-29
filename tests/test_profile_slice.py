"""个人资料分层适配器的聚焦回归。"""

import unittest
from unittest.mock import MagicMock

from app.infrastructure.postgres.profile_reader import PostgresProfileReader
from app.profile.models import ProfileFields
from app.profile.service import ProfileService


class ProfileSliceTests(unittest.TestCase):
    def test_nested_account_maps_protocol_fields_without_guessing_affiliation(self):
        connection = MagicMock()
        row = {
            "account_id": "student-1",
            "personal": {
                "name": "张三",
                "school": "深圳大学",
                "major": "生物医学工程",
                "grade": "2024",
                "student_number": "20240001",
                "training_status": "训练中",
                "affiliation": "training_camp",
                "camp_periods": [],
            },
            "duties": {
                "department": "技术部",
                "active": [{"kind": "ta"}],
            },
            "classroom": None,
        }
        connection.execute.return_value.mappings.return_value.one.return_value = row

        fields = PostgresProfileReader().read(connection, "student-1")

        self.assertEqual(fields.model_dump(), {
            "name": "张三",
            "school": "深圳大学",
            "major": "生物医学工程",
            "grade": "2024",
            "studentNumber": "20240001",
            "department": "技术部",
            "identity": "学员 · 助教",
            "trainingStatus": "在训中",
            "affiliation": "training_camp",
            "associationStatus": None,
            "campPeriods": [],
            "seatInfo": None,
        })
        self.assertNotIn("login", str(connection.execute.call_args.args[0]).lower())
        self.assertNotIn("password", str(connection.execute.call_args.args[0]).lower())

    def test_missing_new_sources_remain_null_and_service_keeps_empty_grants(self):
        reader = MagicMock()
        reader.read.return_value = ProfileFields(
            name=None,
            school=None,
            major=None,
            grade=None,
            studentNumber=None,
            department=None,
            identity=None,
            trainingStatus=None,
            affiliation=None,
            associationStatus=None,
            campPeriods=None,
            seatInfo=None,
        )
        applications = MagicMock()
        applications.current.return_value = []

        profile = ProfileService(reader, applications).read(MagicMock(), "student-2")

        self.assertEqual(profile.accountId, "student-2")
        self.assertEqual(profile.engineerLevels, [])
        self.assertIsNone(profile.affiliation)
        self.assertIsNone(profile.associationStatus)
        self.assertIsNone(profile.campPeriods)
        self.assertIsNone(profile.seatInfo)

    def test_seat_info_uses_explicit_classroom_and_seat_values(self):
        connection = MagicMock()
        connection.execute.return_value.scalar_one_or_none.return_value = "A4 教室"
        fields = PostgresProfileReader()._map_row(
            connection,
            {
                "account_id": "student-3",
                "personal": {},
                "duties": {},
                "classroom": {
                    "classroom_id": "room-a4",
                    "seat_id": "A4",
                    "camp_year": "2026 年卓工训练营",
                },
            },
        )

        self.assertEqual(fields.seatInfo.model_dump(), {
            "campYear": "2026 年卓工训练营",
            "classroom": "A4 教室",
            "seatNumber": "A4",
        })


if __name__ == "__main__":
    unittest.main()
