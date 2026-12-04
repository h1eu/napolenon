# Napoleon

Bộ harness tầng dự án cho [Claude Code](https://claude.com/claude-code). Copy một thư mục `.claude/` vào dự án bất kỳ, Claude sẽ:

- phỏng vấn bạn để chốt kiến trúc, quy ước, toolchain rồi sinh chỉ dẫn riêng cho dự án đó;
- sinh rule, skill, agent riêng từ chỉ dẫn đã chốt;
- giữ trạng thái feature/task xuyên phiên trong file, không dựa vào trí nhớ hội thoại;
- truy vấn code bằng [codegraph](https://github.com/colbymchenry/codegraph) thay vì grep, tra doc thư viện bằng [context7](https://github.com/upstash/context7) thay vì đoán;
- kiểm quy ước, phụ thuộc, số liệu bằng tool Python, không tự chứng nhận.

Chạy song song với [superpowers](https://github.com/obra/superpowers): superpowers lo quy trình chung (brainstorm, plan, TDD, debug, review); napoleon lo phần riêng của từng dự án. Không thay thế nhau.

Toàn bộ nội dung tiếng Việt. Không phụ thuộc thư viện ngoài: Python 3 stdlib + bash.

## Mục lục

- [Cài đặt](#cài-đặt)
- [Bắt đầu nhanh](#bắt-đầu-nhanh)
- [Lệnh](#lệnh)
- [Vòng đời một feature](#vòng-đời-một-feature)
- [Quy tắc Claude phải theo](#quy-tắc-claude-phải-theo)
- [Cấu trúc thư mục](#cấu-trúc-thư-mục)
- [Tools](#tools)
- [Hooks](#hooks)
- [Cập nhật và tuỳ biến](#cập-nhật-và-tuỳ-biến)
- [Phát triển bộ này](#phát-triển-bộ-này)
- [Thiết kế](#thiết-kế)

## Cài đặt

Yêu cầu:

| Thứ | Để làm gì | Cài |
|---|---|---|
| Claude Code | chạy lệnh, skill, hook | [docs](https://code.claude.com/docs) |
| Python 3.9+ | `tools/*.py` | có sẵn trên macOS; Linux: `apt install python3` |
| codegraph | index và truy vấn code | `curl -fsSL https://raw.githubusercontent.com/colbymchenry/codegraph/main/install.sh \| sh` rồi `codegraph install` |
| Node (npx) | context7 MCP | [nodejs.org](https://nodejs.org) |
| superpowers | quy trình chung | `claude plugin install superpowers` hoặc theo README của nó |

Clone bộ về một chỗ cố định:

```bash
git clone https://github.com/h1eu/napolenon ~/napoleon
```

Cài vào dự án:

```bash
~/napoleon/install.sh /đường/dẫn/dự/án
```

```bash
cd /đường/dẫn/dự/án && codegraph init -i
```

`install.sh` tạo `codegraph.json` với `"exclude": [".claude/"]` để tool của harness không lẫn vào kết quả tìm symbol. Đã kiểm trên codegraph 1.6.7. Bản cũ bỏ qua khoá này (0.9.2 là một bản như vậy): `codegraph query` còn trả file trong `.claude/` thì nâng codegraph (`npm i -g @colbymchenry/codegraph@latest`) rồi `codegraph index -f`. Bản 1.x cũng có `codegraph impact|callers|explore` ở dòng lệnh, dùng được khi không có tool MCP.

`install.sh` copy `.claude/` và `.mcp.json`, ghi checksum từng file vào `.claude/.napoleon-manifest` (để `--update` biết file nào dự án đã sửa), tạo `docs/sources/{prd,api,design}/`, thêm `.codegraph/`, `reports/`, `.claude/.napoleon-backup/` vào `.gitignore`, báo nếu thiếu `python3` hay `codegraph`. Không ghi đè file đã có. Dự án đã có `.claude/settings.json` hoặc `.mcp.json` → giữ nguyên, in hướng dẫn gộp hai khoá `hooks` / `mcpServers`.

## Bắt đầu nhanh

**Dự án mới**

```
# bỏ PRD vào docs/sources/prd/, Figma export vào docs/sources/design/, API docs vào docs/sources/api/
/start-build Flutter + BLoC + clean architecture   # xong phỏng vấn thì tự chạy luôn phần /setup-agents
/feature login   # dán đề bài → brief.md → spec → plan → build → verify → done
```

**Dự án có sẵn**

```
/start-build     # có code mà chưa có codebase-report.md thì tự map trước (phần việc của /map-codebase)
/feature <tên>
```

`/map-codebase` và `/setup-agents` vẫn chạy riêng được: muốn báo cáo lại cấu trúc, hoặc kiến trúc đổi cần sinh lại rule.

**Mỗi ngày**: mở Claude Code → hook in 5 dòng "đang ở đâu" → `/feature <tên>` chạy tiếp từ bước đang dở tới `done`. Việc nhỏ, sửa bug thì `/quick <việc>`. Quên thì `/where`. Muốn số liệu thì `/report`. Thấy lỗi lặp thì `/retro`. Tài liệu trong `docs/sources/` đổi thì `/sync-docs`.

Kịch bản chạy tay đầy đủ 15 phút: [tests/smoke.md](tests/smoke.md).

## Lệnh

| Lệnh | Làm gì | Kết quả |
|---|---|---|
| `/map-codebase` | Index codegraph, quét từng thư mục, chạy `audit.py` | `docs/napoleon/codebase-report.md`: số liệu (máy) tách khỏi nhận xét (agent), kèm 3–5 câu hỏi cho bạn |
| `/start-build [mô tả \| đường dẫn tài liệu]` | Đọc `docs/sources/`, phỏng vấn 8 chủ đề một câu một lần. Quy ước không hỏi từng cái: baseline chung + theo stack, bạn chỉ bổ sung | `.claude/instructions/` (project, architecture, conventions, module-map, rules.json, toolchain.json, ADR), khung thư mục rỗng, `features.md`, `state.json` |
| `/setup-agents` | Đọc `instructions/` | `.claude/rules/*.md` theo path, `skills/project-new-feature`, `commands/project-*` cho tác vụ lặp, agent chỉ khi có lý do. Chạy lại được |
| `/feature <tên> [bước]` | Chạy liền spec → plan → build → verify → done; kèm bước thì chỉ làm bước đó. Câu hỏi kỹ thuật đảo ngược được thì tự quyết và ghi lại; chỉ dừng hỏi việc khó đảo ngược, sản phẩm/UX, hoặc khi tool in `DỪNG` | `docs/napoleon/features/<tên>/{spec,plan,verify}.md`, `state.json` |
| `/quick <việc>` | Việc nhỏ (sửa bug, chỉnh nhỏ) không cần spec/plan: `state.py quick` tạo và start một task, bug thì test đỏ trước | Task trong `_quick` của `state.json`, đóng bằng `task done _quick <id>` qua cùng cổng conform + test; việc lớn thì bị đẩy sang `/feature` |
| `/where` | `state.py show` + journal + kiểm thứ đã cũ (`stack.md`, index codegraph, `docs/sources/`) | Không suy luận thêm. Không đặt tên `/status` vì trùng lệnh có sẵn của Claude Code |
| `/stack` | `stack.py` đọc manifest + lockfile | `docs/napoleon/stack.md`: Flutter/Dart, Android (compile/target/minSdk, AGP, Kotlin, Gradle), iOS target, thư viện kèm phiên bản đang dùng và vai trò. Ghi chú của bạn bên dưới khối sinh được giữ |
| `/perf <màn\|flow>` | Cần máy Android thật cắm sẵn, bản release. Khai ca đo, `perf.py` đo mốc, agent `perf-hunter` chỉ nghi phạm, sửa từng thứ một và đo lại; thay đổi "trong nhiễu" bị hoàn lại | Ca trong `toolchain.json`, baseline ở `docs/napoleon/perf.json`, mỗi sửa có ích một commit |
| `/report` | `report.py` | `reports/roadmap.html`, mọi số có ghi nguồn |
| `/retro` | Tìm lỗi lặp ≥ 2 lần | Mỗi lỗi một chỗ chặn: test → rules.json → hook → rule → chữ |
| `/sync-docs [feature]` | `docs/sources/` đổi sau khi đã có harness: `sources.py diff` so với mốc cuối (sha256 + git diff), liệt kê điểm lệch với `instructions/` và spec, hỏi bạn quyết từng điểm | Sửa đúng dòng lệch, ADR khi giữ/đổi kiến trúc, task sửa cho feature đang build, mốc mới trong `state.json` |

## Vòng đời một feature

```
brief ──▶ spec ──▶ plan ──▶ build ──▶ verify ──▶ done
  │        │        │         │          │
  │        │        │         │          └─ fail → về build
  │        │        │         └─ từng task: codegraph_search → TDD → task done (cổng: conform + test theo diff) → commit
  │        │        └─ codegraph_impact cho mỗi symbol sửa; task vào state.json
  │        └─ brainstorming (bounded), tự quyết việc đảo ngược được và ghi lại, hỏi việc khó đảo ngược, yêu cầu đánh số, phủ hết brief
  └─ đề bài nguyên văn của bạn, không sửa sau khi có spec
```

Mọi file của feature nằm ở `docs/napoleon/features/<tên>/`: `brief.md`, `spec.md`, `plan.md`, `verify.md`. Superpowers mặc định ghi `docs/superpowers/`; napoleon ghi đè đường dẫn đó, dự án không có thư mục `docs/superpowers/`.

Verify ba lớp, lớp nào máy làm được thì máy làm:

1. **Máy** — format, analyze, **toàn bộ** test, build từ `toolchain.json`; `conform.py` 0 vi phạm; `audit.py` không thêm cycle, không vượt ranh giới. (Trong lúc build thì chỉ chạy test theo diff — xem `affected.py`.) Spec có mục "Ngân sách hiệu năng" liệt kê ca đo → chạy thêm `perf.py <ca>` nếu có máy Android thật với bản release: vượt ngân sách thì verify fail, không đo được thì việc đó chuyển xuống mục Người và không chặn `done`.
2. **Agent `verifier`** — context riêng, chỉ đọc, nhận spec + diff, không nhận lời giải thích. Trả bảng từng yêu cầu đạt/chưa kèm `file:dòng`. Không bằng chứng = chưa đạt.
   **Agent `bug-hunter`** chạy song song — không chấm spec mà săn kịch bản hỏng: cờ "đang bận" nuốt lần gọi thứ hai, hai lớp gặp nhau, mất mạng rồi có lại, xung đột rồi thử lại, stub trên đường chạy thật. Lỗi nặng → test tái hiện rồi mới sửa. Spec có sẵn mục "Kịch bản lần hai" để những chuyện này thành yêu cầu ngay từ đầu.
3. **Bạn** — những gì máy và verifier không kiểm được (UI trên máy thật, cảm nhận). Mục này **tuỳ chọn**: không chặn `done`, không tool nào đếm hay nhắc; muốn thì tick bằng `state.py human <tên> tick <n>`.

Năm chỗ chặn bằng code, không chặn bằng chữ:

- `state.py feature step` chỉ cho tiến một bước mỗi lần (lùi thì được) và chỉ khi bước hiện tại đã có sản phẩm: sang `plan` cần `spec.md` có yêu cầu đánh số và không còn dòng giữ chỗ (`<…>`, `TODO`), sang `build` cần `plan.md`, ít nhất một task và `plancheck.py` đạt (file task khai có thật, mọi yêu cầu trong spec có task nhận, symbol có trong index codegraph), sang `verify` cần mọi task `done` và mọi yêu cầu trong spec vẫn có task (chưa bỏ) nhận, sang `done` cần lần `state.py verify` gần nhất của lượt này là `pass`. `task start`/`done`/`block` chỉ chạy ở bước `build`; `state.py verify` chỉ ghi ở bước `verify`, và đã ghi `fail` thì phải về build rồi mới ghi được `pass`. `task drop` không bỏ được task duy nhất nhận một yêu cầu, và mỗi lần bỏ ghi một dòng vào `journal.md`.
- Hook `guard.py` chặn Write/Edit file code của dự án khi không có task nào `in_progress` ở một feature đang ở bước build (sau `task start`, hoặc `/quick`). `/quick` bị từ chối khi có feature đang verify.
- Có git thì `verify pass` còn bị từ chối khi code đổi từ lúc vào verify, hoặc khi lần trước `fail` mà code chưa đổi gì từ đó (fail ghi nhầm: `--override "<ai xác nhận>"`, ghi vào journal). Spec mất yêu cầu so với lúc vào build (xoá, thành chữ giữ chỗ, đánh số lại) thì không sang verify được: đổi yêu cầu phải về plan.
- `state.py task done` tự chạy `conform.py` trên file của task và test theo diff; trượt thì task không được đánh done.
- `state.py feature step <tên> done` đọc `verify.md`: còn ô trống ngoài mục "Người" thì không cho sang `done`.

Verify trượt → `state.py verify <tên> fail --issue <nhãn>`; nhãn lấy từ danh sách cố định (thêm nhãn riêng ở `toolchain.json` → `issue_tags`), nhãn lặp ở ≥ 2 feature thì tool nhắc `/retro` để biến nó thành rule. Việc ADR hẹn làm sau và lỗi vừa/nhẹ của bug-hunter → `state.py followup add`, hiện ở `/where` và `/report`; lỗi nặng không hẹn lại, mỗi feature tối đa 5 followup mở.

Trạng thái chỉ sửa qua `state.py` (hook chặn sửa tay). Mở phiên mới chỉ cần `/where`.

## Quy tắc Claude phải theo

Nằm trong [`.claude/CLAUDE.md`](.claude/CLAUDE.md), dưới 100 dòng, luôn nạp. Tóm tắt:

| Quy tắc | Cơ chế ép |
|---|---|
| Codegraph trước grep | skill `using-codegraph`; `/map-codebase` và bước plan gọi codegraph; hook `guard.py` chặn grep đệ quy tên symbol có trong index và trả luôn kết quả trong lời chặn, `guard.py --post` nhắc các lần còn lọt |
| Sửa file nguồn chỉ bằng Write/Edit | hook `guard.py` chặn `cat >`, `sed -i`, `tee`, python ghi file (kể cả ghi qua biến đường dẫn); mở lối bằng `NAPOLEON_ALLOW_BASH_WRITES=1` |
| Đóng task bằng `state.py task done` | hook `guard.py` chặn pipe sau `task done` (`\| tail` che mã thoát, commit sau `&&` vẫn chạy khi task trượt) |
| Sửa code chỉ khi có task đang làm (`task start` ở build, hoặc `/quick`) | hook `guard.py` chặn Write/Edit file code khi không task nào `in_progress` ở feature đang build; mở lối bằng `NAPOLEON_ALLOW_UNTRACKED_EDITS=1` |
| Không tự bỏ việc hay gọt yêu cầu khi không có người xem | `task drop` từ chối task duy nhất nhận một yêu cầu và ghi journal; cổng verify chặn khi spec mất yêu cầu so với lúc vào build |
| Mỗi quy ước phải có chỗ chặn hoặc nhãn `[tay]` | `conform.py --coverage`; `/setup-agents` không kết thúc khi còn lỗi |
| Tra doc trước khi dùng API lạ | context7 trong `.mcp.json`; verifier có mục "API chưa tra doc" |
| Tìm trước, viết sau — không tạo bản thứ hai của thứ đã có trong `core/` | bước build gọi `codegraph_search`; verifier có mục "Code trùng" |
| Comment chỉ cho "vì sao" | `conform.py` rule `max-comment-ratio` |
| Quy ước chung của bạn áp mọi dự án, không hỏi lại | khối "Chung" trong `templates/conventions.md` copy nguyên văn vào mỗi dự án; `/start-build` chỉ hỏi bổ sung |
| Viết ít nhất mà đủ: codebase → thư viện chuẩn → thư viện đã cài → một dòng → tối thiểu; không thêm gì ngoài spec | bước build của skill `auto`; verifier có mục "Code thừa"; ô "Không có code thừa so với spec" trong `verify.md` chặn `done` |
| Báo xong kèm phần chưa làm: đã bỏ qua gì, chưa kiểm gì, rủi ro nào | `CLAUDE.md`; chưa có chỗ chặn bằng máy |
| Thiết kế là luật (kiến trúc lẫn UI); muốn lệch → hỏi → ADR | `architecture.md`, `module-map.md`, mục "Design nguồn" trong spec; `audit.py` bắt vượt ranh giới; verifier đối chiếu design |
| Mơ hồ → phân loại: đảo ngược được thì tự quyết và ghi lại; khó đảo ngược hoặc sản phẩm/UX thì hỏi một câu trắc nghiệm, dừng chờ | `CLAUDE.md`; mục "Tự quyết hay hỏi" của skill vòng feature; mục `## Tự quyết` trong spec |
| Vòng tự chạy dừng đúng lúc | `state.py` in `DỪNG:` khi một task trượt cổng 3 lần liên tiếp cùng loại lỗi hoặc verify fail 3 lần liên tiếp |
| Một nguồn sự thật cho state dùng ở ≥ 2 nơi; nơi khác quan sát | bảng "Nguồn sự thật dùng chung" trong `architecture.md`, chốt ở `/start-build`; verifier kiểm |
| Logic tái dùng → manager class, ngoài `presentation/`, có test, một việc | `rules.json` naming + location; bảng "Logic tái dùng" |
| Trạng thái và số liệu chỉ qua tool | `state.py`, `audit.py`, `report.py`; hook chặn Write/Edit vào `state.json` |
| Task chỉ xong khi máy nói xong | `state.py task done` chạy `conform.py` + test theo diff trước khi đổi trạng thái |
| Gọn: mô tả ≤ 3 dòng, chỉ phải làm / cấm | test `test_docs.py` ép |
| Một vòng lặp chính; subagent chỉ khi cần song song, cô lập, hoặc phân quyền | bộ lõi có đúng hai agent, đều chỉ đọc và context cô lập; `/setup-agents` phải ghi lý do khi sinh agent |

## Cấu trúc thư mục

Trong repo này:

```
.claude/
├── CLAUDE.md                 lõi, luôn nạp
├── settings.json             5 hook
├── commands/                 11 lệnh
├── skills/
│   ├── napoleon-core/        phân vai, file ở đâu, tool nào khi nào
│   ├── architecture-interview/   phỏng vấn + references/ (clean, MVI, BLoC, MVVM, DI, navigation, testing)
│   ├── writing-conventions/  conventions.md ↔ rules.json
│   ├── generating-project-agents/  tiêu chí skill vs agent
│   ├── auto/                 vòng feature tự chạy: 5 bước, cổng, khi nào tự quyết, khi nào dừng
│   ├── verifying/            3 lớp
│   └── using-codegraph/      câu hỏi → tool
├── agents/                   verifier.md (đối chiếu spec) · bug-hunter.md (săn lỗi vận hành) · perf-hunter.md (tìm nguyên nhân giật)
├── tools/                    state.py plancheck.py conform.py audit.py affected.py stack.py perf.py report.py implementation.py
│                             sources.py usage.py + guard.py (hook) + funcs.py globs.py cgdb.py imports.py + 3 hook .sh
├── templates/                khuôn cho mọi file sinh ra
├── instructions/             (trống) /start-build sinh
└── rules/                    (trống) /setup-agents sinh
.mcp.json                     codegraph + context7
install.sh
tests/                        unittest + bash + smoke.md
bench/                        bench.py + tasks.json: so agent có và không có napoleon
docs/superpowers/             spec và plan của chính bộ này
```

Trong dự án sau khi dùng:

```
.claude/instructions/         CÁCH làm việc: project, architecture, conventions, module-map,
                              rules.json, toolchain.json, routes.md, decisions/ADR-*.md
.claude/rules/*.md            rule ≤ 15 dòng theo path, trỏ về instructions/
.claude/skills/project-*/     skill riêng dự án (có dấu generated)
.claude/commands/project-*.md lệnh cho tác vụ lặp của dự án (có dấu generated)
docs/sources/                 TÀI LIỆU BẠN ĐƯA: prd/ api/ design/ — tool chỉ đọc
docs/napoleon/                ĐANG Ở ĐÂU: state.json, journal.md, codebase-report.md, stack.md,
                              implementation.md, features/<tên>/{brief,spec,plan,verify}.md
reports/roadmap.html          sinh bởi report.py, gitignore
.codegraph/                   index codegraph, gitignore
```

Ba loại thư mục, ba chủ sở hữu: `docs/sources/` của bạn (tool chỉ đọc), `instructions/` cách làm việc (sinh một lần, bạn sửa tay được), `docs/napoleon/` đang ở đâu (chỉ tool ghi). Không có `context/`, `drafts/`, `commands/` ngoài `.claude/`: quy ước nằm ở `instructions/`, code dở nằm ở git branch, lệnh nằm ở `.claude/commands/`.

## Tools

Chạy từ gốc dự án. Mọi tool nhận `--root DIR`.

### `state.py`

```bash
python3 .claude/tools/state.py init
python3 .claude/tools/state.py show [--brief|--json]
python3 .claude/tools/state.py feature add|step|show <tên> [bước]
python3 .claude/tools/state.py task add <feature> "<title>" [--files a,b] [--new c] [--reqs 1,3] [--symbols X,Y] [--routes /a,/b]
python3 .claude/tools/state.py task set <feature> <id> [--files] [--new] [--reqs] [--symbols]   # thay nguyên danh sách của cờ có mặt
python3 .claude/tools/state.py quick "<việc>" [--files a,b] [--new c]   # việc nhỏ: tạo và start task trong _quick
python3 .claude/tools/state.py task start <feature> <id>
python3 .claude/tools/state.py task done <feature> <id> [--skip-tests] [--skip-conform]
python3 .claude/tools/state.py task block <feature> <id> "<lý do>"
python3 .claude/tools/state.py task drop <feature> <id> "<lý do>"     # task không còn cần: không tính vào cổng và số liệu
python3 .claude/tools/state.py verify <feature> pass|fail [--issue <nhãn>] [--note "..."] [--override "<ai xác nhận>"]
python3 .claude/tools/state.py human <feature> list|tick <n>|tick-all
python3 .claude/tools/state.py followup add <feature> "<việc>" [--source ADR-012] [--severity vua|nhe] | list [--all] | done <id>
python3 .claude/tools/state.py session note <feature> "<ghi chú>"
```

Ghi `docs/napoleon/state.json` atomic; `session note` append `journal.md`. Tên feature `[a-z0-9-]`. State cũ (version 1) đọc được, tự nâng lên version 2 khi ghi. Mỗi task giữ `spans`: `task start` mở một quãng, `task done` và `task block` đóng nó; `usage.py` cộng thời gian và token theo các quãng này.

`task done` là cổng: chạy `conform.py --files <file của task>` rồi test theo diff (`affected.py`), trượt thì task giữ nguyên trạng thái và in lý do. Xong thì lưu sha HEAD làm mốc diff cho task sau. `--skip-*` ghi thẳng lý do vào `state.json` và hiện trong `/report`.
Conform không chạy được hoặc quá giờ cũng tính là trượt.
`feature step <tên> done` chặn khi `verify.md` còn ô trống ngoài mục "Người"; ô trong mục Người không chặn và không được đếm.
`verify --issue` chỉ nhận nhãn có sẵn cộng `issue_tags` trong `toolchain.json`; nhãn lạ thì in danh sách và thoát 1.
`followup add` chặn khi feature đã có `followup_max` (mặc định 5) followup mở, từ chối `--severity nang`, và đòi `--severity` khi `--source bug-hunter`. `followup list` xếp mức vừa trước.
`task drop` cần lý do, không áp lên task hay feature đã done, từ chối khi task là task duy nhất nhận một yêu cầu, và ghi một dòng vào `journal.md`. `quick` từ chối khi còn việc nhỏ dở hoặc có feature đang verify.
Các cổng chuyển bước và cổng `verify pass` mô tả ở [Vòng đời một feature](#vòng-đời-một-feature); docstring đầu `state.py` liệt kê đủ.

### `plancheck.py`

```bash
python3 .claude/tools/plancheck.py <feature>
```

Plan có khớp spec, đĩa và index không; cổng sang build của `state.py` gọi tool này. Trên task chưa bỏ: task nào cũng khai `--files`; file trong `--files` có thật, trừ file khai `--new` (file `--new` thì chưa được có) — chỉ xét với task chưa bắt đầu, vì task đã chạy có thể đã xoá file nó khai; mọi số yêu cầu ở mục "Yêu cầu" và "Kịch bản lần hai" có task nhận qua `--reqs`, không số nào dùng ở cả hai mục; symbol ở `--symbols` có trong index codegraph (không đọc được index thì bỏ qua phần này). Exit 1 khi có vi phạm.

### `conform.py`

Soi code theo `instructions/rules.json`. In `path:dòng: rule-id: thông điệp`, exit 1 nếu có vi phạm, 2 nếu rules.json thiếu/hỏng.

| Loại rule | Trường | Bắt gì |
|---|---|---|
| `forbidden-import` | `in`, `forbid[]` | import cấm trong một vùng (domain không import Flutter) |
| `naming` | `in`, `class_regex` | tên class trong file loại X |
| `location` | `pattern`, `must_be_under` (tiền tố, glob, hoặc list) | file loại X phải nằm dưới thư mục Y |
| `max-lines` | `in`, `max` | file quá dài |
| `max-comment-ratio` | `in`, `max_ratio`, `min_lines` | quá nhiều comment |
| `max-function-lines` | `in`, `max`, `allow_functions[]` | hàm quá dài |
| `max-params` | `in`, `max`, `constructors`, `allow_functions[]` | hàm quá nhiều tham số (`constructors: false` để tha data class; `allow_functions` tha đích danh) |
| `forbidden-pattern` | `in`, `regex`, `allow[]`, `message`, `skip_strings`, `allow_with_comment` | hardcode: mã màu, icon bộ khác, API cấm. Luôn bỏ dòng comment; `allow_with_comment` tha dòng có comment vì sao |
| `no-sibling-import` | `base`, `allow[]` | feature import feature khác — một rule thay cho N² rule |
| `comment-language` | `in`, `require_regex`, `min_words`, `allow[]` | comment sai ngôn ngữ: dòng comment có ≥ `min_words` từ Latin mà không khớp `require_regex` (vd chữ có dấu tiếng Việt); bỏ `code`, trích ngắn, URL, định danh, chỉ thị lint |

Khoá `exclude` (list glob) ở cấp cao nhất loại code sinh khỏi mọi rule; `audit.py` và `affected.py` dùng chung danh sách đó.
Glob kiểu fnmatch; `*` và `**` đều khớp qua `/`, `**/` khớp cả 0 thư mục. Import đọc bằng regex cho Dart, Kotlin, Swift, TS/JS, Python; hàm đọc bằng quét ký tự (`funcs.py`), không AST.

```bash
python3 .claude/tools/conform.py --coverage
```

Soi chính bộ quy ước: dòng trong `conventions.md` chưa gắn `[rule: <id>]` hoặc `[tay]` (lỗi), nhãn trỏ rule không tồn tại (lỗi), rule không khớp file nào hoặc không quy ước nào nhắc tới (cảnh báo).

### `audit.py`

```bash
python3 .claude/tools/audit.py [--source auto|codegraph|scan] [--module-depth 2] [--json]
```

Cycles (Tarjan), phụ thuộc giữa module, vi phạm ranh giới so với bảng "Phụ thuộc cho phép" trong `module-map.md`, dep ngoài, file mồ côi.

Nguồn cạnh file → file:
- `codegraph` (mặc định khi có `.codegraph/codegraph.db`, đã kiểm trên codegraph 1.4): mọi cạnh `calls/references/instantiates/implements/extends` giữa hai node ở hai file khác nhau. Cạnh `imports` của codegraph trỏ vào node import cùng file nên không dùng; node `kind=import` dùng để đếm dep ngoài. Schema đọc lúc chạy, bảng node chọn theo tỉ lệ cạnh resolve được; không nhận dạng được → rơi về `scan`.
- `scan`: regex import. Dart theo đường dẫn và `package:`; Kotlin theo khai báo `package` + symbol; TS tương đối; Python theo module. Swift không có import giữa file cùng module.

Output luôn ghi `source:` và các `ghi chú:` (ngôn ngữ chưa resolve, Kotlin/Swift không tính mồ côi từ scan, dương tính giả mồ côi từ codegraph do DI/expect-actual). Không trộn hai nguồn. File Dart `part of` được tính là có người dùng qua `part '...'` của thư viện chủ; dep ngoài từ codegraph bỏ import của test và `.claude/`.

### `stack.py`

```bash
python3 .claude/tools/stack.py [--no-probe]   # sinh/cập nhật docs/napoleon/stack.md
python3 .claude/tools/stack.py --check        # exit 1 khi manifest đổi mà stack.md chưa theo
```

"README kỹ thuật" của dự án, sinh từ `pubspec.yaml/.lock`, `.fvmrc`, Gradle (`build.gradle*`, `settings.gradle*`, `libs.versions.toml`, gradle wrapper), Xcode (`project.pbxproj`, `Podfile(.lock)`, `Package.resolved`), `package.json/-lock`, `pyproject.toml`/`requirements.txt`. Mỗi thư viện có cột **Khai báo** (constraint), **Đang dùng** (từ lockfile — phiên bản để tra context7) và **Vai trò** (HTTP, DI, state…) để agent thấy đã có thư viện cho việc đó. Không ghi giờ sinh: chạy lại khi không đổi gì thì file không đổi. Flutter chưa ghim bằng `.fvmrc` thì lấy từ `flutter --version` và ghi rõ nguồn. `/map-codebase` và `/start-build` gọi tool này; hook SessionStart thêm một dòng khi `stack.md` cũ; lớp Máy của verify chạy `--check`.

### `perf.py`

```bash
python3 .claude/tools/perf.py <ca> [--runs 3] [--save-baseline] [--json]   # ca khai ở toolchain.json mục "perf"
python3 .claude/tools/perf.py <ca> -- "input swipe 900 1100 180 1100 300"  # ca tạm
python3 .claude/tools/perf.py --list
```

Đo độ mượt của một thao tác trên máy Android thật (cần `adb`, app đang mở, bản release). Đọc thời điểm present từ `dumpsys SurfaceFlinger --latency` trước và sau thao tác, tính khung rớt theo **chu kỳ làm tươi của chính máy đó** (không giả định 60 Hz), FPS, p50/p90/max. Chạy lặp lấy trung vị; `reset` trong ca đưa app về chỗ cũ giữa các lần. Quãng dừng > 200 ms: tối đa (số lệnh − 1) quãng được coi là nghỉ giữa hai lệnh adb, còn lại tính là **đứng hình** và nằm trong thống kê. `--save-baseline` ghi `docs/napoleon/perf.json`; lần sau in chênh lệch và chỉ kết luận "tốt hơn/tệ hơn" khi dải kết quả hai bên không chồng nhau, baseline đo trên máy khác thì không so. Exit 1 khi vượt ngân sách của ca (`max_dropped_pct`, `max_p90_ms`, `min_fps`), exit 2 khi không đo được (không có máy, không thấy layer, bảng 127 khung bị tràn, quá ít khung). Chưa có bản iOS.

### `affected.py`

```bash
python3 .claude/tools/affected.py [--base HEAD] [--files a,b] [--max-ratio 0.6] [--json]
```

File đổi (git diff + file chưa track) → ai import chúng bắc cầu → file test chạm tới → in lệnh chạy đúng nhóm test đó. Chạy **toàn bộ** khi: không có git hoặc mốc sai, file đổi chưa có trong đồ thị import (file mới), file đổi khớp `full_test_when` trong `toolchain.json` (pubspec, DI, router, theme, l10n), hoặc số test ảnh hưởng vượt `--max-ratio`. Lan tới file "tổng đài" (`affected_hubs` trong `toolchain.json`, vd router và DI; file code sinh luôn tính) thì dừng, không đi tiếp sang ai import nó — không thì sửa một màn sẽ kéo theo mọi test dựng cả app. `state.py task done` gọi tool này; bước verify không dùng.

### `report.py`

Sinh `reports/roadmap.html` một file, không CDN. Nguồn: `state.json`, `git log`, codegraph, `verify.md`, `audit.py`. Mỗi bảng có dòng "nguồn: …"; thiếu nguồn → "không có dữ liệu". Muốn thêm số → sửa `report.py`, không sửa HTML.
Mục Verify đếm "máy + verifier" (ô mục Người không tính), kèm số lần verify mỗi feature; mục "Việc hẹn lại" liệt kê followup đang mở kèm mức.

Mục "Công sức theo task" lấy từ `usage.py`.

### `usage.py`

```bash
python3 .claude/tools/usage.py
```

Thời gian và token của từng task. Thời gian là tổng các quãng `task start` → `task done`/`block` trong `state.json`, nên gồm cả lúc chờ người. Token cộng từ transcript Claude Code của dự án (`~/.claude/projects/…`, kể cả subagent) rơi vào các quãng đó: token ra, token vào (gồm ghi cache), đọc cache. Mỗi message đếm một lần. Transcript chỉ có trên máy đã chạy phiên; không thấy thì ghi "không có dữ liệu", không ghi 0. Không quy ra tiền.

Giới hạn, vì token gán theo khung giờ chứ không theo phiên: phiên khác chạy cùng lúc trong dự án cũng được cộng vào task; phiên mở từ thư mục con của dự án không được tính (worktree dưới `.claude/worktrees/` thì có); `state.json` mang sang máy khác thì token là của máy đang đọc; task `done` mà chưa `start` không có quãng nên không hiện. `task start` một task sẽ đóng quãng còn mở của task khác.

### `implementation.py`

Sinh `docs/napoleon/implementation.md`: Tổng quan, Task, Thay đổi theo task, Test và bằng chứng, Route và màn, Nguồn sự thật, Logic tái dùng, Quyết định và việc hẹn lại. `state.py` gọi lại sau mỗi lần ghi nên file nằm trong commit của task; hook `guard.py` chặn sửa tay. `task add --routes /a,/b` gắn route cho task; `routes.md` (template `.claude/templates/routes.md`) khai route → màn, `route_pattern` trong `toolchain.json` (regex một nhóm bắt) tìm route trong code mà `routes.md` chưa khai. Sha của task trong file chậm một nhịp: bản trong commit của chính task ghi "commit kế tiếp", sha thật hiện ở lần ghi state sau; `/where` và `/report` làm mới.

## Hooks

Trong `.claude/settings.json`. Chỉ `guard.py` chặn; các hook còn lại luôn exit 0.

| Event | Script | Làm gì |
|---|---|---|
| `PreToolUse` (Bash\|Grep\|Write\|Edit…) | `guard.py` | **chặn**: ghi file nguồn bằng Bash (`cat >`, `sed -i`, `tee`, python ghi file, kể cả qua biến đường dẫn), pipe sau `state.py task done`, Write/Edit thẳng vào `state.json`, Write/Edit file code dự án khi không task nào `in_progress` ở feature đang build (bỏ qua `.claude/`, `docs/napoleon/`, `docs/sources/`, `reports/`, file cấu hình `*.gradle.kts`/`*.config.js`; mở lối: `NAPOLEON_ALLOW_UNTRACKED_EDITS=1`), và grep đệ quy đúng một tên symbol có trong index codegraph (lời chặn mang luôn đáp án: nơi định nghĩa, quan hệ trong graph, file và dòng xuất hiện; không có lối thoát). Mở lối cho ghi file: `NAPOLEON_ALLOW_BASH_WRITES=1`. Mỗi quyết định ghi một dòng vào `reports/guard.jsonl`; `guard.py --stats [--json]` đếm lại, `/report` có mục "Hook chặn". Chính hook lỗi → cho lệnh qua (không khoá phiên), báo ra stderr và ghi dòng `crash` vào log |
| `PostToolUse` (Bash\|Grep) | `guard.py --post` | các lần grep tên symbol còn lọt cổng → nhắc dùng codegraph. Không chặn |
| `PostToolUse` (Edit\|Write) | `check.sh` | format rồi analyze file vừa sửa theo `toolchain.json`; output trả về Claude qua `additionalContext`. Không có `toolchain.json` → im lặng |
| `Stop` | `codegraph-sync.sh` | có file đổi và có codegraph → `codegraph sync` |
| `SessionStart` | `session-start.sh` | in ≤ 5 dòng từ `state.py show --brief` |

`toolchain.json` do `/start-build` sinh:

```json
{
  "by_ext": {
    ".dart": { "format": "dart format {file}", "analyze": "dart analyze {file}" },
    ".kt":   { "format": "ktlint -F {file}", "analyze": "" }
  },
  "test": "flutter test",
  "build": "flutter build apk --debug"
}
```

## Cập nhật và tuỳ biến

Cập nhật bộ trong dự án:

```bash
~/napoleon/install.sh /đường/dẫn/dự/án --update
```

Đè: commands, skills lõi, agents lõi, tools, templates, `CLAUDE.md`. Không đụng: `settings.json`, `.mcp.json`, `instructions/`, `rules/`, `docs/napoleon/`. Nhờ `.claude/.napoleon-manifest`, file chỉ là bản cũ của bộ thì đè thẳng; file dự án đã sửa riêng thì được lưu trước vào `.claude/.napoleon-backup/<giờ>/` (đuôi `.bak`, để `CLAUDE.md` hay `SKILL.md` cũ không bị nạp lại) và in ra tên. Gộp lại đúng phần dự án tự thêm, đừng chép đè cả file lên bản mới. Dự án cài trước khi có manifest thì mọi file khác bộ đều được lưu, kèm lời báo "có thể là sửa riêng".

File do `/setup-agents` sinh có dòng `<!-- napoleon:generated -->` ngay sau frontmatter. Chạy lại `/setup-agents` chỉ đè file có dấu này; muốn giữ sửa tay thì xoá dòng đó.

Quy ước có hai tầng:
- **Chung, áp mọi dự án** — khối "Chung" trong [`.claude/templates/conventions.md`](.claude/templates/conventions.md) của repo này. Đổi quan điểm → sửa ở đây, `install.sh --update`, dự án mới tự có; dự án cũ chạy `/retro` để đồng bộ.
- **Riêng dự án** — khối "Theo stack" và "Bổ sung của bạn" trong `instructions/conventions.md`, chốt ở `/start-build`. Máy hoá được → `rules.json` (skill `writing-conventions` có bảng quy ước → loại rule). Thêm loại rule mới: sửa `conform.py` + test.

## Phát triển bộ này

```bash
tests/run.sh
```

Chạy unittest (stdlib) cho các tool trong `.claude/tools/` và `bench/bench.py` (với agent giả) + `test_docs.py` (frontmatter, độ dài, dấu generated, YAML-safe, nhãn quy ước, agent khai đủ tool MCP) + bash test cho hooks (gồm `guard.py`) và `install.sh`. Fixture: `tests/fixtures/flutter_mini` (6 file Dart, mỗi loại rule một vi phạm, một cycle) và DB codegraph giả.

So hành vi agent khi có và không có napoleon (tốn token thật, cần `claude` trong PATH):

```bash
bench/bench.py --runs 3
```

Mỗi đề trong `bench/tasks.json` chạy trên bản sao `flutter_mini` ở hai nhánh: `tran` (chỉ fixture) và `napoleon` (`install.sh` + `rules.json`; chưa `/start-build`, chưa `codegraph init -i`). Cả hai đo bằng một thước: dòng thêm trong `lib/` và `test/`, vi phạm `conform.py` mới so với trước khi chạy, chi phí, lượt, thời gian và token ra do `claude -p --output-format json` báo. In trung vị, ghi mọi lần chạy vào `reports/bench.json`; lần lỗi được liệt kê, không tính vào trung vị, và lần không đổi file nào trong `lib/` hay `test/` cũng là lỗi. Đề được nối thêm câu "không hỏi lại" vì `-p` không có ai trả lời. Chưa chấm đúng sai của code sinh ra. `acceptEdits` không cho agent chạy Bash, nên nhánh napoleon không gọi được `state.py` hay test; cả hai nhánh đều thừa hưởng plugin và cấu hình trong `~/.claude` của máy.

Không có `claude` dòng lệnh đã đăng nhập thì chạy tay: `bench/bench.py --prepare DIR` dựng sẵn hai nhánh (DIR phải nằm ngoài repo này, không thì nhánh `tran` thừa hưởng `CLAUDE.md` của napoleon), mở một phiên Claude Code ở mỗi thư mục với cùng một đề, rồi `bench/bench.py --measure DIR`. Cách này không có số chi phí, lượt, thời gian. Fixture chưa khai `flutter_bloc` trong `pubspec.yaml` nên agent ở cả hai nhánh không chạy được analyze hay test.

Quy ước khi sửa bộ:
- Test trước, code sau. Mọi tool, hook, install đều có test chạy được không cần codegraph thật.
- `CLAUDE.md` ≤ 100 dòng; description skill/agent ≤ 3 dòng; description chứa `: ` phải bọc ngoặc kép.
- Không thêm dependency. Không thêm agent nếu không đạt một trong ba tiêu chí.

## Thiết kế

- Spec: [docs/superpowers/specs/2026-11-08-napoleon-design.md](docs/superpowers/specs/2026-11-08-napoleon-design.md)
- Plan triển khai: [docs/superpowers/plans/2026-11-08-napoleon.md](docs/superpowers/plans/2026-11-08-napoleon.md)

Nguồn ý tưởng: [claude-code-ultimate-guide / core](https://github.com/FlorianBruniaux/claude-code-ultimate-guide/tree/main/guide/core) (repository harness, 3 vòng phản hồi, lỗi lặp → chặn bằng máy), [When to fold subagents into your main agent loop](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop) (một vòng lặp chính, 3 tiêu chí subagent), [Harnessing Claude's intelligence](https://claude.com/resources/articles/harnessing-claudes-intelligence) (progressive disclosure, hỏi "bỏ được gì"), và harness của dự án Flora AI (evidence có exit code, quick path có ngưỡng).

Ngoài phạm vi v1: đóng gói plugin, eval với golden examples, prune định kỳ, memory chia sẻ team, Codex/Cursor, parse AST.

## License

MIT
