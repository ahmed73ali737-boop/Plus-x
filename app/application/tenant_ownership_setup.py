"""Platform-only preparation; activation remains an offline maintenance operation."""
from app.application.ports_tenant_ownership_setup import TenantOwnershipSetupRepository
from app.domain.accounts import require_platform
from app.domain import tenant_ownership_setup as rules


class TenantOwnershipSetup:
    def __init__(self, repository: TenantOwnershipSetupRepository):
        self.repository = repository

    def inspect(self, tx, actor):
        require_platform(actor)
        receipt = self.repository.receipt(tx)
        if receipt:
            return {'mode': 'applied', 'receipt': receipt}
        return {'mode': 'prepare_only', 'activation_requires_maintenance': True,
                **self.repository.inventory(tx)}

    def validate(self, tx, actor, body, *, export=False):
        require_platform(actor)
        rules.require_open(self.repository.receipt(tx))
        plan, report = self.repository.validate(tx, rules.request_plan(body, export=export))
        if export:
            rules.require_exportable(report, body['expected_fingerprint'])
        return {'plan': plan, 'report': report, 'activation_requires_maintenance': True}
