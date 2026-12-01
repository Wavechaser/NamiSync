from __future__ import annotations

from dataclasses import fields
from types import SimpleNamespace

import pytest

import namisync.core.models as model_module
import namisync.core.review as review_module
from namisync.core.models import ScanWarning, ScanWarningCode
from namisync.core.review import (
    MAX_PLAN_DOMAIN_RETAINED_BYTES,
    MAX_PLAN_INFORMATIONAL_RETAINED_BYTES,
    MAX_PLAN_REVIEW_ROWS,
    PlanReviewAdmission,
    PlanReviewProducerAdmission,
    ReviewFactLimitExceeded,
    ReviewLimitAxis,
    ReviewPopulation,
    ReviewTreeKind,
    admit_retained_plan_scan,
    adopt_plan_scan_result,
    exceeds_population_wall,
    require_population_measure,
    _PlanReviewLimitSignal,
)
from tests._plan_review_fixtures import (
    SOURCE_ROOT,
    _directory,
    _file,
    _fill_final_ledger,
    _scan,
    _unsupported,
)


def test_population_measure_primitives_preserve_exact_first_excess_semantics(
) -> None:
    assert require_population_measure(2, "test population") == 2
    assert not exceeds_population_wall(
        2,
        limit=2,
        field_name="test population",
    )
    assert exceeds_population_wall(
        3,
        limit=2,
        field_name="test population",
    )
    with pytest.raises(
        TypeError,
        match="test population must be a non-Boolean integer",
    ):
        exceeds_population_wall(
            True,
            limit=2,
            field_name="test population",
        )
    with pytest.raises(
        ValueError,
        match="test population must be nonnegative",
    ):
        require_population_measure(-1, "test population")


@pytest.mark.parametrize(
    ("fact", "population", "axis", "row_limit", "byte_limit"),
    (
        (
            ReviewFactLimitExceeded.plan_domain_rows(),
            ReviewPopulation.DOMAIN,
            ReviewLimitAxis.ROWS,
            MAX_PLAN_REVIEW_ROWS,
            None,
        ),
        (
            ReviewFactLimitExceeded.plan_domain_retained_bytes(),
            ReviewPopulation.DOMAIN,
            ReviewLimitAxis.RETAINED_BYTES,
            None,
            MAX_PLAN_DOMAIN_RETAINED_BYTES,
        ),
        (
            ReviewFactLimitExceeded.plan_informational_rows(),
            ReviewPopulation.INFORMATIONAL,
            ReviewLimitAxis.ROWS,
            MAX_PLAN_REVIEW_ROWS,
            None,
        ),
        (
            ReviewFactLimitExceeded.plan_informational_retained_bytes(),
            ReviewPopulation.INFORMATIONAL,
            ReviewLimitAxis.RETAINED_BYTES,
            None,
            MAX_PLAN_INFORMATIONAL_RETAINED_BYTES,
        ),
    ),
)
def test_review_limit_facts_are_exact_typed_contracts(
    fact: ReviewFactLimitExceeded,
    population: ReviewPopulation,
    axis: ReviewLimitAxis,
    row_limit: int | None,
    byte_limit: int | None,
) -> None:
    assert fact == ReviewFactLimitExceeded(
        "review_fact_limit_exceeded",
        ReviewTreeKind.PLAN,
        population,
        axis,
        row_limit,
        byte_limit,
    )


@pytest.mark.parametrize(
    ("charge", "fact"),
    (
        (
            {"domain_rows": 150_000},
            ReviewFactLimitExceeded.plan_domain_rows(),
        ),
        (
            {"domain_bytes": MAX_PLAN_DOMAIN_RETAINED_BYTES},
            ReviewFactLimitExceeded.plan_domain_retained_bytes(),
        ),
        (
            {"informational_rows": 150_000},
            ReviewFactLimitExceeded.plan_informational_rows(),
        ),
        (
            {
                "informational_bytes": MAX_PLAN_INFORMATIONAL_RETAINED_BYTES,
            },
            ReviewFactLimitExceeded.plan_informational_retained_bytes(),
        ),
    ),
)
def test_admission_accepts_exact_limit_and_rejects_first_excess(
    charge: dict[str, int],
    fact: ReviewFactLimitExceeded,
) -> None:
    admission = PlanReviewAdmission()
    admission.admit(**charge)
    with pytest.raises(_PlanReviewLimitSignal) as caught:
        admission.admit(**{key: 1 for key in charge})
    assert caught.value.fact == fact


def test_final_admission_is_atomic_with_fixed_precedence() -> None:
    admission = PlanReviewAdmission()
    with pytest.raises(
        ValueError,
        match="plan informational retained bytes must be nonnegative",
    ):
        admission.admit(
            domain_rows=MAX_PLAN_REVIEW_ROWS + 1,
            informational_bytes=-1,
        )
    _fill_final_ledger(admission)

    admission = PlanReviewAdmission()
    with pytest.raises(_PlanReviewLimitSignal) as caught:
        admission.admit(
            domain_rows=MAX_PLAN_REVIEW_ROWS + 1,
            domain_bytes=MAX_PLAN_DOMAIN_RETAINED_BYTES + 1,
            informational_rows=MAX_PLAN_REVIEW_ROWS + 1,
        )
    assert caught.value.fact == ReviewFactLimitExceeded.plan_domain_rows()
    _fill_final_ledger(admission)
    with pytest.raises(_PlanReviewLimitSignal):
        admission.admit(domain_rows=1)


def test_source_checks_are_counter_free_and_independent_of_final_ledger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 2)
    retained = PlanReviewAdmission()
    admission = PlanReviewProducerAdmission()
    assert type(admission) is PlanReviewProducerAdmission
    assert not hasattr(retained, "fresh")
    assert not hasattr(retained, "require_source_rows")
    assert not hasattr(retained, "require_informational_source_rows")
    assert not hasattr(admission, "admit")
    assert not hasattr(admission, "fresh")
    admission.require_source_rows(2)
    admission.require_source_rows(2)
    admission.require_informational_source_rows(2)
    admission.require_informational_source_rows(2)
    with pytest.raises(_PlanReviewLimitSignal) as domain:
        admission.require_source_rows(3)
    with pytest.raises(_PlanReviewLimitSignal) as informational:
        admission.require_informational_source_rows(3)
    assert type(domain.value) is _PlanReviewLimitSignal
    assert type(informational.value) is _PlanReviewLimitSignal
    assert domain.value.fact == ReviewFactLimitExceeded.plan_domain_rows()
    assert informational.value.fact == (
        ReviewFactLimitExceeded.plan_informational_rows()
    )
    _fill_final_ledger(retained)


def test_plan_review_capabilities_reject_cross_role_use() -> None:
    value = _scan(SOURCE_ROOT)
    with pytest.raises(TypeError, match="plan review admission"):
        adopt_plan_scan_result(value, PlanReviewAdmission())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="plan review admission"):
        admit_retained_plan_scan(  # type: ignore[arg-type]
            value,
            PlanReviewProducerAdmission(),
        )


def test_scan_domain_and_warning_sources_are_independently_admitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 2)
    value = _scan(
        SOURCE_ROOT,
        files=(_file("one.bin"),),
        directories=(_directory("folder"),),
        warnings=(
            ScanWarning(ScanWarningCode.DISAPPEARED, "one.bin"),
            ScanWarning(ScanWarningCode.ACCESS_DENIED, "folder"),
        ),
    )
    retained = PlanReviewAdmission()
    assert adopt_plan_scan_result(
        value,
        PlanReviewProducerAdmission(),
    ) is value
    _fill_final_ledger(retained)


def test_scan_adoption_refuses_domain_at_first_excess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 1)
    record = _file("valid.bin")
    value = _scan(SOURCE_ROOT, files=(record, record))

    with pytest.raises(_PlanReviewLimitSignal) as raised:
        adopt_plan_scan_result(value, PlanReviewProducerAdmission())

    assert raised.value.fact == ReviewFactLimitExceeded.plan_domain_rows()


def test_scan_adoption_refuses_information_after_valid_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 1)
    record = _file("valid.bin")
    warning = ScanWarning(ScanWarningCode.DISAPPEARED, "gone.bin")
    value = _scan(
        SOURCE_ROOT,
        files=(record,),
        warnings=(warning, warning),
    )

    with pytest.raises(_PlanReviewLimitSignal) as raised:
        adopt_plan_scan_result(value, PlanReviewProducerAdmission())

    assert raised.value.fact == (
        ReviewFactLimitExceeded.plan_informational_rows()
    )


@pytest.mark.parametrize("population", ("files", "directories", "unsupported", "warnings"))
def test_scan_adoption_real_population_boundary(population: str) -> None:
    record = {
        "files": _file("file.bin"),
        "directories": _directory("folder"),
        "unsupported": _unsupported("link.bin"),
        "warnings": ScanWarning(ScanWarningCode.DISAPPEARED, "gone.bin"),
    }[population]
    values = {"files": (), "directories": (), "unsupported": (), "warnings": ()}
    values[population] = (record,) * MAX_PLAN_REVIEW_ROWS
    admitted = _scan(SOURCE_ROOT, **values)

    assert adopt_plan_scan_result(
        admitted,
        PlanReviewProducerAdmission(),
    ) is admitted

    values[population] = (record,) * (MAX_PLAN_REVIEW_ROWS + 1)
    excessive = _scan(SOURCE_ROOT, **values)
    expected = (
        ReviewFactLimitExceeded.plan_informational_rows()
        if population == "warnings"
        else ReviewFactLimitExceeded.plan_domain_rows()
    )
    with pytest.raises(_PlanReviewLimitSignal) as raised:
        adopt_plan_scan_result(excessive, PlanReviewProducerAdmission())

    assert raised.value.fact == expected


@pytest.mark.parametrize("count", (0, 1, 1_024), ids=("0", "1", "1024"))
def test_scan_adoption_performs_no_repeated_leaf_certification(
    count: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file_record = _file("file.bin")
    directory = _directory("folder")
    unsupported = _unsupported("link.bin")
    warning = ScanWarning(ScanWarningCode.DISAPPEARED, "gone.bin")
    value = _scan(
        SOURCE_ROOT,
        files=(file_record,) * count,
        directories=(directory,) * count,
        unsupported=(unsupported,) * count,
        warnings=(warning,) * count,
    )
    leaf_ids = {id(file_record), id(directory), id(unsupported), id(warning)}
    certifications: list[int] = []

    def count_leaf_certification(value: object, *args: object) -> type:
        if not args and id(value) in leaf_ids:
            certifications.append(id(value))
        return type(value, *args)

    monkeypatch.setattr(review_module, "type", count_leaf_certification, raising=False)
    monkeypatch.setattr(model_module, "type", count_leaf_certification, raising=False)

    assert adopt_plan_scan_result(value, PlanReviewProducerAdmission()) is value
    assert certifications == []


def test_scan_adoption_requires_the_exact_scan_result_type() -> None:
    value = _scan(SOURCE_ROOT)
    lookalike = SimpleNamespace(
        **{
            field.name: getattr(value, field.name)
            for field in fields(value)
        }
    )

    with pytest.raises(TypeError):
        adopt_plan_scan_result(lookalike, PlanReviewProducerAdmission())
