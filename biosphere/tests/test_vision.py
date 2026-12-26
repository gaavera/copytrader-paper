"""La cámara como sensor: lo que mide, lo que avisa y lo que se niega a decir."""

import numpy as np
import pytest
from biosphere.experiments.canopy_camera import blurred, canopy, with_algae
from biosphere.intelligence.vision import (
    COVERAGE_CEILING,
    Coverage,
    VisionError,
    coverage,
    excess_green,
    leaf_area_index,
)


@pytest.fixture(scope="module")
def half() -> tuple[np.typing.NDArray[np.float64], float]:
    return canopy(0.5)


def test_it_recovers_the_coverage_it_was_given(half: tuple) -> None:
    """Lo mínimo exigible: contar bien lo que hay en una imagen que se generó contándolo."""
    picture, real = half
    measured = coverage(picture)
    assert abs(measured.fraction - real) < 0.02
    assert measured.usable


def test_intensity_does_not_move_it(half: tuple) -> None:
    """El índice va sobre cromaticidad: una sombra multiplica los tres canales y se cancela."""
    picture, _ = half
    shaded = picture.copy()
    shaded[:, 120:200] *= 0.45
    assert abs(coverage(shaded).fraction - coverage(picture).fraction) < 0.01


def test_saturation_is_caught_because_chromaticity_stops_existing(half: tuple) -> None:
    """Lo que no sobrevive al sol directo: con los canales al tope ya no hay proporción que valga."""
    picture, _ = half
    burnt = np.clip(picture * 4.0, 0, 1)
    measured = coverage(burnt)
    assert measured.warnings
    assert "saturados" in measured.warnings[0]
    assert not measured.usable


def test_blur_is_caught_because_soft_edges_count_as_leaf(half: tuple) -> None:
    picture, real = half
    measured = coverage(blurred(picture, 6.0))
    assert measured.fraction > real * 1.2  # sobreestima de verdad
    assert any("nítida" in warning for warning in measured.warnings)


def test_algae_are_not_caught_and_that_is_declared(half: tuple) -> None:
    """El fallo peor: una cobertura creíble y equivocada, sin nada en la imagen que lo delate.

    Queda como test para que nadie suponga que los avisos cubren todo. El verde de un alga es verde,
    y distinguirlo exige saber qué hay en el sustrato, no mirar mejor la foto.
    """
    picture, real = half
    measured = coverage(with_algae(picture))
    assert measured.fraction > real * 1.05  # mete un error apreciable
    assert not measured.warnings  # y no hay forma de verlo en la imagen


def test_the_uncertainty_comes_from_the_threshold_nobody_can_justify(half: tuple) -> None:
    """Un parámetro arbitrario no produce un error, produce incertidumbre, y se publica."""
    picture, _ = half
    narrow = coverage(picture, slack=0.01)
    wide = coverage(picture, slack=0.08)
    assert wide.uncertainty > narrow.uncertainty
    assert narrow.fraction == wide.fraction  # el valor no cambia; lo que cambia es lo que se sabe


def test_a_closed_canopy_gets_no_number(half: tuple) -> None:
    """Donde la inversión amplifica tanto que la cifra hablaría del umbral y no del cultivo."""
    area = leaf_area_index(Coverage(fraction=0.97, uncertainty=0.01))
    assert area.value is None
    assert "amplifica" in area.reason


def test_bare_soil_gets_no_number() -> None:
    area = leaf_area_index(Coverage(fraction=0.0, uncertainty=0.0))
    assert area.value is None
    assert "no se ve vegetación" in area.reason


def test_a_flagged_image_never_produces_an_index(half: tuple) -> None:
    """Si la cobertura no es de fiar, el índice que salga de ella tampoco: no se publica."""
    picture, _ = half
    area = leaf_area_index(coverage(np.clip(picture * 4.0, 0, 1)))
    assert area.value is None
    assert "saturados" in area.reason


def test_the_error_grows_as_the_canopy_closes() -> None:
    """La razón del techo, comprobada: la misma incertidumbre pesa cada vez más."""
    growing = [leaf_area_index(Coverage(fraction=f, uncertainty=0.01)) for f in (0.3, 0.6, 0.9)]
    spreads = [area.uncertainty for area in growing]
    assert all(spread is not None for spread in spreads)
    assert spreads[0] < spreads[1] < spreads[2]  # type: ignore[operator]
    # La amplificación va como 1/(1−cobertura), así que entre 0,9 y 0,3 la razón es exactamente
    # 0,7/0,1 = 7. Comprobar el número exacto, y no «crece», ata el test a la física y no a la
    # implementación: si alguien cambiara la fórmula por otra parecida, esto se enteraría.
    assert spreads[2] == pytest.approx(7 * spreads[0])  # type: ignore[operator]


def test_the_index_matches_the_law_it_says_it_uses() -> None:
    """Si el código y la fórmula documentada se separasen, la documentación sería decoración."""
    area = leaf_area_index(Coverage(fraction=0.8, uncertainty=0.0), extinction=0.7)
    assert area.value == pytest.approx(-np.log(1 - 0.8) / 0.7)


def test_an_impossible_extinction_is_refused() -> None:
    with pytest.raises(VisionError, match="fuera de lo físico"):
        leaf_area_index(Coverage(fraction=0.5, uncertainty=0.0), extinction=0.0)


def test_bytes_instead_of_fractions_are_refused() -> None:
    """Un error fácil de cometer y que daría cobertura cero sin quejarse."""
    with pytest.raises(VisionError, match="divide entre 255"):
        excess_green(np.full((4, 4, 3), 128.0))


def test_a_grey_image_is_not_a_colour_image() -> None:
    with pytest.raises(VisionError, match="alto × ancho × 3"):
        excess_green(np.zeros((4, 4)))


def test_green_scores_above_soil() -> None:
    """La propiedad de la que vive todo lo demás."""
    picture = np.asarray([[[0.18, 0.42, 0.12], [0.35, 0.26, 0.20]]])
    index = excess_green(picture)
    assert index[0, 0] > 0.1 > index[0, 1]


def test_the_ceiling_is_where_the_module_says_it_is() -> None:
    just_under = leaf_area_index(Coverage(fraction=COVERAGE_CEILING - 0.01, uncertainty=0.005))
    just_over = leaf_area_index(Coverage(fraction=COVERAGE_CEILING + 0.01, uncertainty=0.005))
    assert just_under.value is not None
    assert just_over.value is None
