# Napoleon — tầng dự án cho Claude Code

Napoleon bổ sung cho superpowers phần **riêng của từng dự án**: kiến trúc đã chốt, quy ước, trạng thái feature/task xuyên phiên, truy vấn code bằng codegraph, tool bằng code để không ảo giác số liệu. Superpowers lo quy trình chung (brainstorm, plan, TDD, debug, review). Chi tiết phân vai: skill `napoleon-core`.

## Bắt đầu phiên
1. Có `.claude/instructions/project.md` → đọc nó trước. Chưa có → dự án chưa `/start-build`.
2. Chạy `python3 .claude/tools/state.py show --brief` để biết đang ở feature nào, bước nào, task nào dở.
3. Không đọc toàn bộ `instructions/`. Rule theo path trong `.claude/rules/` tự nạp phần cần khi sửa file.
4. Cần biết thư viện, phiên bản, SDK, minSdk/iOS target → đọc `docs/napoleon/stack.md` (sinh từ manifest bằng `/stack`), không đoán.

## Quy tắc cứng
- **Sửa file nguồn chỉ bằng Write/Edit.** Không `cat >`, `sed -i`, `tee`, script python ghi file. Hook `guard.py` chặn; cần thật thì đặt `NAPOLEON_ALLOW_BASH_WRITES=1` và nói rõ vì sao.
- **Sửa code chỉ khi có task đang làm.** `task start` ở bước build, hoặc `/quick` cho việc nhỏ. Hook `guard.py` chặn Write/Edit file code khi không task nào `in_progress`.
- **Codegraph trước grep.** Tìm symbol, file, ai gọi ai, ảnh hưởng khi sửa → `codegraph_*` (chưa thấy tool → nạp qua ToolSearch), hoặc Bash `codegraph query <tên>`. Grep cho chuỗi văn bản thuần (string literal, log, config) và để xem trong một file đã biết. Hook `guard.py` chặn grep đệ quy tên symbol trong thư mục code. Xem skill `using-codegraph`.
- **Tra doc, không đoán.** Dùng API thư viện ngoài lần đầu trong phiên → context7 (`resolve-library-id` → `query-docs`), đúng phiên bản cột "Đang dùng" trong `docs/napoleon/stack.md`.
- **Không thêm thư viện thứ hai cho cùng một việc.** Cột "Vai trò" trong `stack.md` đã có thư viện lo → dùng nó. Muốn thêm/nâng thư viện → hỏi, rồi chạy `/stack`.
- **Trạng thái chỉ qua `state.py`.** Không sửa tay `docs/napoleon/state.json` (hook chặn). Không ghi tiến độ vào nơi khác.
- **Đóng task bằng `state.py task done`.** Lệnh tự chạy `conform.py` + test theo diff; trượt thì task không done. Không tự tuyên bố xong.
- **Số liệu chỉ qua tool.** `audit.py`, `conform.py`, `report.py`. Không gõ tay con số vào báo cáo. Muốn thêm số → sửa tool.
- **Không nhảy bước feature.** spec → plan → build → verify → done; `/feature <tên>` chạy liền tới `done`, còn `state.py feature step` vẫn chỉ tiến một bước mỗi lần và chặn khi bước hiện tại chưa xong. verify fail → `state.py verify <tên> fail --issue <nhãn>` rồi về build. Tool in `DỪNG` → dừng, hỏi người dùng.
- **Báo xong kèm phần chưa làm.** Cuối mỗi lần báo xong: một hai dòng nêu đã bỏ qua gì, chưa kiểm gì, rủi ro nào. Không có thì ghi "không".
- **Trả lời tiếng Việt.** Tên file, lệnh, code tiếng Anh.

## Quy tắc code
- **Tìm trước, viết sau.** Trước khi tạo hàm/widget/class mới: `codegraph_search` tên gần giống và xem `core/`/`common/`. Có rồi → dùng hoặc mở rộng, không tạo bản thứ hai.
- **Viết ít nhất mà đủ.** Dừng ở bậc đầu tiên giải trọn việc: đã có trong codebase → thư viện chuẩn hoặc nền tảng → thư viện đã cài (`stack.md`) → một dòng đọc được → code tối thiểu. Không option, wrapper, abstraction "để sau" ngoài spec. Không cắt: validate ở biên, xử lý lỗi, bảo mật, accessibility, yêu cầu trong spec.
- **Comment chỉ cho "vì sao".** Không banner, không docstring lặp tên hàm, không giải thích code hiển nhiên. `conform.py` bắt tỉ lệ comment.
- **Thiết kế là luật.** `instructions/architecture.md`, `module-map.md` và design UI (Figma/ảnh) không tự lệch, không tự thêm bớt. Muốn lệch → hỏi, được duyệt → ADR; việc ADR hẹn làm sau → `state.py followup add`.
- **Mơ hồ → phân loại.** Kỹ thuật, đảo ngược được → tự quyết, ghi vào mục `## Tự quyết` của spec. Kỹ thuật, khó đảo ngược (schema lưu trữ, route/API công khai, auth, thư viện mới, lệch kiến trúc hay design) → hỏi kèm khuyến nghị. Sản phẩm/UX → hỏi trung lập. Không chắc → hỏi. Hỏi thì một câu trắc nghiệm, dừng chờ.
- **Một nguồn sự thật.** Trạng thái dùng ở ≥ 2 nơi → một owner phát ra (Flow/Stream/Listenable), các nơi quan sát. Không nơi nào giữ bản sao rồi tự đồng bộ. Bảng owner ở `architecture.md#Nguồn sự thật dùng chung`.
- **Logic tái dùng → class riêng** (`XxxManager`/`XxxRuntime`), inject qua DI, có test riêng, nằm ngoài `presentation/`. Một class một việc; > ~300 dòng → tách.

## Lệnh
| Lệnh | Dùng khi |
|---|---|
| `/map-codebase` | Muốn báo cáo lại cấu trúc dự án có sẵn. `/start-build` tự làm phần này khi chưa có report. |
| `/start-build` | Dự án mới hoặc chưa có `instructions/`. Phỏng vấn → sinh chỉ dẫn + khung thư mục, rồi làm luôn phần `/setup-agents`. |
| `/setup-agents` | Kiến trúc đổi, cần sinh lại rule/skill/agent riêng dự án. |
| `/feature <tên> [bước]` | Làm một feature. Không truyền bước → chạy liền tới `done`; truyền bước → chỉ bước đó. |
| `/quick <việc>` | Sửa bug, chỉnh nhỏ: không spec/plan, vẫn qua cổng `task done`. |
| `/where` | Mở phiên mới, muốn biết đang ở đâu, thứ gì đã cũ. |
| `/stack` | Thêm/nâng thư viện hoặc SDK. Sinh lại `docs/napoleon/stack.md`. |
| `/perf <màn\|flow>` | Màn giật. Đo trên máy Android thật, tìm nguyên nhân, sửa từng thứ, đo lại. |
| `/report` | Sinh `reports/roadmap.html`. |
| `/retro` | Thấy lỗi lặp lại. Biến nó thành test/rule/hook. |
| `/sync-docs [feature]` | Tài liệu trong `docs/sources/` đổi. So với mốc cuối, hỏi bạn quyết từng điểm lệch. |

## Tool (chạy từ gốc dự án)
- `python3 .claude/tools/state.py --help` — feature/task/verify/human/followup.
- `python3 .claude/tools/conform.py` — soi code theo `instructions/rules.json`; `--coverage` soi chính bộ rule.
- `python3 .claude/tools/audit.py` — cycles, ranh giới module, dep ngoài, file mồ côi.
- `python3 .claude/tools/affected.py` — file đổi → test nào cần chạy.
- `python3 .claude/tools/stack.py` — tech stack + phiên bản → `docs/napoleon/stack.md`; `--check` báo khi cũ.
- `python3 .claude/tools/perf.py <ca>` — khung rớt/FPS của một thao tác trên máy Android thật; `--save-baseline` ghi mốc để so.
- `python3 .claude/tools/sources.py diff` — `docs/sources/` đổi gì so với mốc, harness trích dẫn ở đâu.
- `python3 .claude/tools/report.py` — roadmap.html.
- `python3 .claude/tools/usage.py` — thời gian và token theo task, từ quãng `task start`/`done` và transcript Claude Code trên máy này.
- `python3 .claude/tools/implementation.py` — bảng task/file đổi/test/route/nguồn sự thật → `docs/napoleon/implementation.md`; `state.py` tự gọi sau mỗi lần ghi, không sửa tay.

## Khi viết agent/skill/rule cho dự án
- Mô tả ≤ 3 dòng. Chỉ ghi việc phải làm và việc cấm. Không giải thích dài.
- Một agent một việc. Mặc định sinh skill; agent chỉ khi cần song song, context cô lập, hoặc phân quyền khác.
- Agent dùng tool MCP nào thì phải khai tool đó trong frontmatter `tools:`.
- File sinh ra: frontmatter ở dòng 1, dòng đầu thân là `<!-- napoleon:generated -->`.

## Vị trí
- `.claude/instructions/` — cách làm việc trong dự án này (sinh bởi `/start-build`), có `routes.md` (route → màn).
- `.claude/rules/` — rule ngắn theo path (sinh bởi `/setup-agents`).
- `docs/sources/{prd,api,design}/` — tài liệu bạn đưa; tool chỉ đọc.
- `docs/napoleon/` — đang ở đâu: `state.json`, `journal.md`, `codebase-report.md`, `stack.md`, `implementation.md`, `features/<tên>/{brief,spec,plan,verify}.md`.
- Spec/plan của feature **luôn** ở `docs/napoleon/features/<tên>/`, kể cả khi gọi superpowers brainstorming/writing-plans. Không tạo `docs/superpowers/` trong dự án.
- `reports/` — sinh ra, không sửa tay.
