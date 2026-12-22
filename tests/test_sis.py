"""The shared student-records interface (sis.py): Blackbaud behind it reads
exactly what it read before."""

from insights import blackbaud as bb
from insights import rosters, sis

from .fake_sky import person, section
from .test_blackbaud import admin, bbapp, connect  # noqa: F401


def test_blackbaud_is_the_default_and_its_errors_are_records_errors(bbapp):
    with bbapp.test_request_context():
        assert sis.choice() == "blackbaud"
        assert sis.name() == "Blackbaud"
        assert isinstance(sis.provider(), sis.BlackbaudProvider)
        assert rosters.section_sis_id(42) == "bb-42"
    assert issubclass(bb.BlackbaudError, sis.SisError)
    assert issubclass(bb.NotConnected, sis.SisError)


def test_not_connected_reads_as_off(bbapp):
    with bbapp.test_request_context():
        assert not sis.connected()


def test_provider_reads_match_the_blackbaud_helpers(bbapp, admin):
    assert connect(bbapp, admin).status_code == 200
    sky = bbapp.extensions["sky"]
    sky.sections = [section(501, 501, "SCI2", "Chemistry", "1", 77, "Full Year",
                            [person(1, "Avery", "Admin", "head@school.test", leader=True),
                             person(2, "Ana", "Aspen", "ana@school.test")])]
    with bbapp.test_request_context():
        assert sis.connected()
        p = sis.provider()
        r = bb.reader()
        label = p.year_label("2026-27")
        assert label == bb.year_label(r, "2026-27")
        assert p.levels() == bb.levels(r)
        assert p.terms(label) == bb.terms(r, label)
        assert p.academic_rosters(label, []) == bb.academic_rosters(r, label, [])
        assert p.students() == bb.students(r)
        # A Blackbaud reader handed to older code is wrapped, a provider passes through.
        assert isinstance(sis.as_provider(r), sis.BlackbaudProvider)
        assert sis.as_provider(p) is p
        for f in ("advisories", "meetings", "staff", "lists", "attendance_write"):
            assert sis.supports(f)
