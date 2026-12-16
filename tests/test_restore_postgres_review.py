from hashlib import sha256

import pytest
from tools.restore_postgres_review import fingerprints, validated_target


def test_only_local_isolated_restore_targets():
    prefix='postgresql+psycopg://127.0.0.1:5432/'
    db='px_restore_'+'a'*32
    assert validated_target(prefix+db).database==db
    for url in [prefix+'postgres',prefix+'px_restore_main',prefix+db+'?host=other',
                'postgresql+psycopg://other/'+db,'sqlite:///'+db]:
        with pytest.raises(ValueError):
            validated_target(url)


def test_review_requires_explicit_unique_fingerprints():
    valid=sha256(b'example').hexdigest()
    assert fingerprints([valid])=={valid}
    for raw in [[],[valid,valid],[valid.upper()],['x'],[None],valid]:
        with pytest.raises(ValueError):
            fingerprints(raw)
