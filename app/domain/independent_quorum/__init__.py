"""Offline adaptation of business_transformer.approvals.domain, all policy only."""


def unanimous(authorities, approvals, executor):
    """Each current independent actor counts once. Never accept a partial electorate."""
    eligible = set(authorities)
    approvers = set(approvals)
    return (bool(eligible) and len(eligible) == len(authorities) and executor not in eligible
            and approvers == eligible and len(approvers) == len(approvals))
