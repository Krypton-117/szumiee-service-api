"""从认证通过记录读取本人证书展示摘要。"""

import sqlalchemy as sa

from app.api.certification import Certificate
from app.core.accounts import BUSINESS_SCHEMA
from app.profile.learning import LEVEL_ALIASES, LEVELS


class AccountCertificateReader:
    """将认证表中已通过且有签发时间的记录映射为证书列表。"""

    def __call__(self, connection, account_id: str) -> list[Certificate]:
        """只读取当前账号，不把申请中的记录当作证书。"""

        rows = connection.execute(sa.text(f"""
            select c.certification_id, c.level, c.granted_at,
                   to_timestamp(c.admin_at / 1000.0)::date as admin_issued_on,
                   account.name as holder_name
            from {BUSINESS_SCHEMA}.certification c
            join {BUSINESS_SCHEMA}.account account
              on account.account_id = c.student_id
            where c.student_id = :account_id
              and c.status = 'passed'
              and (c.granted_at is not null or c.admin_at is not null)
            order by c.granted_at desc nulls last, c.certification_id
        """), {'account_id': account_id}).mappings().all()

        names = dict(LEVELS)
        result: list[Certificate] = []
        for row in rows:
            level = LEVEL_ALIASES.get(str(row['level']))
            issued_on = row.get('granted_at')
            if issued_on is not None:
                issued_on = issued_on.date()
            else:
                issued_on = row.get('admin_issued_on')
            if level is None or issued_on is None:
                continue
            result.append(Certificate(
                applicationId=str(row['certification_id']),
                level=level,
                title=f"{names[level]}工程师证书",
                holderName=str(row['holder_name']),
                issuedOn=issued_on,
                number=None,
            ))
        return result
