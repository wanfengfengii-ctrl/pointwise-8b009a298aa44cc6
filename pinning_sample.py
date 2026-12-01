from dataclasses import dataclass

from tests.support import browser

PIN_GRID = (2, 0)


@dataclass(frozen=True)
class Sample:
    href: str
    paper_mark_id: int
    film_mark_id: int
    other_film_mark_id: int
    shift_id: int
    revision: int


def reviewed_point(client, href, medium, x, y):
    form = client.get(href).forms[medium]
    result = client.post(form.action, form.point(x, y), expected=201)
    mark_id = int(result.only("data-pick-mark"))
    client.post(href + "/review", {"mark_id": mark_id})
    return mark_id


def seed(client, job_no="Needle"):
    opened = client.post("/jobs", {
        "job_no": job_no,
        "paper_width": 8, "paper_height": 8,
        "film_width": 4, "film_height": 4,
        "origin_x": 2, "origin_y": 0,
    }, expected=303)
    href = opened.location
    film = reviewed_point(client, href, "film", 1, 0)
    other = reviewed_point(client, href, "film", 2, 0)
    paper = reviewed_point(client, href, "paper", *PIN_GRID)
    shift = client.post(href + "/place", {"kind": "shift", "dx": 1, "dy": 0}, expected=201)
    revision = int(client.get(href).only("data-placement-revision"))
    return Sample(href, paper, film, other, int(shift.only("data-action-id")), revision)


def expect_pin_grid(page, role, *mark_ids):
    actual = {mark_id for mark_id, _, point in page.marks(role) if point == PIN_GRID}
    if actual != set(mark_ids):
        raise AssertionError(f"{role} 在 {PIN_GRID} 显示 {sorted(actual)}，预期 {sorted(mark_ids)}")


def check_ordinary(client):
    sample = seed(client)
    href = sample.href
    original = client.post(href + "/issue", expected=201)
    expect_pin_grid(original, "worksheet", sample.film_mark_id, sample.paper_mark_id)

    turned = client.post(href + "/place", {"kind": "ccw"}, expected=201)
    expect_pin_grid(client.get(href), "live", sample.film_mark_id, sample.paper_mark_id)
    client.post(href + "/undo", {"action_id": turned.only("data-action-id")})
    client.post(href + "/undo", {"action_id": sample.shift_id})
    expect_pin_grid(client.get(href), "live", sample.other_film_mark_id, sample.paper_mark_id)
    later = client.post(href + "/issue", expected=201)
    expect_pin_grid(later, "worksheet", sample.other_film_mark_id, sample.paper_mark_id)
    expect_pin_grid(client.get(original.location), "worksheet", sample.film_mark_id, sample.paper_mark_id)
    print(f"针格 {PIN_GRID} 的原样张 {original.location} 保存标记 {sample.film_mark_id} 和 {sample.paper_mark_id}。")
    print(f"撤销右移后的普通样张 {later.location} 保存标记 {sample.other_film_mark_id} 和 {sample.paper_mark_id}。")


if __name__ == "__main__":
    with browser() as client:
        check_ordinary(client)
