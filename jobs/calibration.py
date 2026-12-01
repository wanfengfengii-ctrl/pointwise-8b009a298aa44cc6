from dataclasses import dataclass

from jobs.media import GridExtent, MediaPair, Point


class CalibrationError(ValueError):
    pass


@dataclass(frozen=True)
class Calibration:
    media: MediaPair

    @property
    def origin(self) -> Point:
        return self.media.origin


def calibrate_media(paper: Point, film: Point, origin: Point) -> Calibration:
    for name, dimensions in (('印纸', paper), ('透明片', film)):
        if (not isinstance(dimensions, (tuple, list)) or len(dimensions) != 2
                or any(type(value) is not int or value <= 0 for value in dimensions)):
            raise CalibrationError(f'{name}宽高必须为正整数格。')
    if not isinstance(origin, (tuple, list)) or len(origin) != 2:
        raise CalibrationError('共同原点需要两个整数坐标。')
    paper_grid = GridExtent(*paper)
    film_grid = GridExtent(*film)
    if not (paper_grid.contains(origin) and film_grid.contains(origin)):
        raise CalibrationError('共同原点必须在印纸和透明片的有效范围内。')
    return Calibration(MediaPair(paper_grid, film_grid, tuple(origin)))
