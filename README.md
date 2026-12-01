# 暗房叠片校样台

社区暗房学员用格纸比对透明片，为助教留下片上修版点和印纸套准点。助教调整片位、核点并签样，冲印员按样张号查回签发时的片界和逐点修版单。

## 运行

需要 Python 3.11 和标准库。在工程根目录运行：

```sh
python3 -B -m proof.server --db darkroom.sqlite3 --port 8765
```

浏览器访问 `http://127.0.0.1:8765/`。可以录入工作单，也可以载入课程样例。数据库文件保存工作单、对位事件、旧页上下文、标记和签样。重启后原号仍可领取。重复载入样例回到原单，保留人工工作。

## 课程样例

1. 载入课程样例，登记 40×40 印纸和 32×32 透明片，共同原点为 (0,0)。
2. 逆时针转四分之一圈，在两个浏览器标签打开当时的校样。一个标签准备用修版控件，另一个用套准控件。
3. 从另一页右移 10 格，再按动作号撤销旋转。当前排版保留右移，两张旧页仍可提交。
4. 分别从两个旧控件提交 (0,1)。修版回执显示透明片 (11,0)，套准回执显示印纸 (0,1)。
5. 回到当前校样。按两个标记号分别复核，再签样，记录样张号。
6. 冲印员按原号查看固定片界和修版单。签后再右移，随片点在当前校样上继续移动，原样张仍可查回上述点位。
7. 再次载入课程样例，继续原工作单。

格点横轴向右、纵轴向上，范围为 `0 <= x < 宽` 和 `0 <= y < 高`。两种介质使用相同的登记原点。对位按录入顺序应用，平移单位为纸面格；旋转围绕固定登记原点，逆时针将相对坐标 `(x,y)` 变成 `(-y,x)`。撤销是有独立版本的事件，旧页依据当时已经发生的动作和撤销解释取点。两种取点都要求点击在纸内，修版点还须在旧页所示片界内。片点后来移出印纸时保留在清单中，格纸图层只绘可见部分。页面和修版单以标记号区分同位置的多条记录。

## HTTP 接口

POST 使用 `application/x-www-form-urlencoded`。单号为 1–64 个 ASCII 字母、数字、下划线或连字符，首字符须为字母或数字。以下 `{job}` 为单号。

| 方法与路径 | 输入与结果 |
| --- | --- |
| `GET /` | 开单、样例入口和已有工作单。 |
| `POST /jobs` | `job_no`, `paper_width`, `paper_height`, `film_width`, `film_height`, `origin_x`, `origin_y`。成功以 303 跳转至校样。 |
| `POST /sample` | 无字段。载入项目内课程样例，303 返回原单入口。 |
| `GET /jobs/{job}` | 当前片界、纸面点位、复核状态及两个独立取点控件。 |
| `POST /jobs/{job}/place` | `kind=cw` 或 `kind=ccw`，或者 `kind=shift` 并附 `dx`, `dy`。返回动作号和排版。 |
| `POST /jobs/{job}/undo` | `action_id`。只撤销本单尚有效的指定动作，返回当前排版。 |
| `POST /jobs/{job}/pick` | `context`, `purpose`, `x`, `y`。保留原 HTML 控件的隐藏字段。`film` 表示修版，`paper` 表示套准。回执给出编号、介质和当时的当前点位。 |
| `POST /jobs/{job}/review` | `mark_id`。重复提交同一编号返回已复核状态。 |
| `POST /jobs/{job}/issue` | 无字段。201 返回固定样张，`Location` 为其查回地址。 |
| `GET /jobs/{job}/proofs/{id}` | 按号读取固定校样和修版单。页面查样控件也可用 `GET /jobs/{job}/lookup?proof_id={id}`。 |
| `POST /jobs/{job}/pin-orders` | 领双层同位针记。`revision` 为校样页所见版，`paper_mark_id`、`film_mark_id` 为同单已复核、纸内同格的两点。201 跳转同位单页，每单只领一次。 |
| `GET /jobs/{job}/pin-orders/{id}` | 同位单页：针格、两点介质坐标、下针排版与报实状态，附夹存与报实控件。 |
| `POST /jobs/{job}/pin-orders/{id}/clamp` | `basis_revision` 为所见当前版号，确认独立夹存。 |
| `POST /jobs/{job}/pin-orders/{id}/report` | `x`、`y` 为实针纸格，`basis_revision` 为下针排版版号。200 指向实记页，同号同格重报复领原执。 |
| `GET /jobs/{job}/pin-receipts/{receipt}` | 实记页：首次报实的针格、两点原号及下针排版依据。 |

请求或业务输入无效返回 400。未知工作单和不能按本单查回的样张返回 404。重复单号、签样资格不足返回 409。数据库操作失败返回 503。串单或不匹配的取点上下文、越界点、错单动作及错单复核都会明示失败。签样资格要求至少一条本单已复核标记，签样只纳入当时已复核的条目。签存任何部分失败都撤回本次新增。同位针记的领单、保护、夹存、报实与签样联动规则见 `PINNING.md`。

## Python 接口

`proof.server.initialize_workbench(path)` 初始化持久文件。`jobs.catalog.open_database(path)` 建立连接。普通接口调用由调用方用 `jobs.catalog.transaction(db)` 包裹；只读查询可用 `write=False`。`release.issue.issue` 自己开始并完成签样事务，应使用事务外连接。浏览器入口按此规则组织请求。

| 业务 | Python 入口 |
| --- | --- |
| 开单与样例 | `jobs.intake.open_job`、`jobs.sample.load_sample` |
| 对位与历史 | `alignment.moves.place`、`alignment.undo.undo`、`alignment.history.current_placement`、`placement_at` |
| 校样与取点 | `proof.workbench.view`、`submit_pick`；受理已解析的业务参数可调用 `marks.intake.pick` |
| 复核 | `marks.review.review` |
| 签样与领取 | `release.issue.issue`、`release.archive.lookup` |
| 同位针记 | `pinning.orders.claim_order`、`clamp_order`、`pinning.report.report_pin`、`pinning.ledger.PinLedger` |

## 回归与演示

```sh
python3 -B check_project.py
python3 -B -m tests.test_http
```

回归使用临时数据库、真实表单和标准库本地 HTTP。演示完成课程样例中旧页取点、复核、签样和按号查回，输出的点位来自返回页面。它也显示签后移片的当前校样与原样张。演示数据库在运行结束后由临时目录清理。
