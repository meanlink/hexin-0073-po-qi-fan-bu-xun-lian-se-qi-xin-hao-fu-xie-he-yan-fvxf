# 泊旗 · 帆布训练色旗信号覆写核验

西港纪念馆的四名志愿者用模拟旗卡做图案排序教学。纸本课程能记颜色和图章，却常遗漏布面覆盖，以及台前看到次序与教案不同的问题。本 API 结合人工图案表的词袋分类和实际摆位的几何叠盖，保存两次范例和教员见证。旗序和类别均为虚拟课堂内容。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18502/health
curl -fsS http://127.0.0.1:18502/openapi.json
```

网关、后端、PostgreSQL 为 18502、19502、18002，Redis 保存 Worker 心跳。端口、数据库口令、JWT 与 seed 在环境文件配置。backend/domain 是业务，backend/migrations 为关系和约束，重复 seed 不改摆位和见证历史。宿主设置 DATABASE_URL、REDIS_URL、JWT_SECRET、PROJECT_ID，运行 uvicorn main:app 和 python -m core.queue_worker。许可见 LICENSE。

| 账号 | 演示密码 | 职责 |
|---|---|---|
| admin | admin-hexin-demo | 建课程现场、独立见证可见顺序 |
| operator | operator-hexin-demo | 摆卡、更换位置、后台判读 |
| viewer | viewer-hexin-demo | 查课程牌、分类和被退回的摆放 |

用 POST /auth/login 获取 Bearer 凭证。角色在 core/access.py 与迁移 001，旗色、图章和类别见 catalog.py 与迁移 010/020，见证与退位见 evidence.py 与迁移 030，参考样本版（cue plate）与换版见 domain/plates.py 与迁移 040。

## 样本版（换版）规则

判读所依据的参考样本按不可变版本 `cue_plates` 管理，任何时刻只有一版 active：

- `POST /cue-plates`（admin）提交整版新样本（每类至少 3 份、版内 ref 唯一），新版先以 inactive 落库；`POST /cue-plates/{code}/activate` 在单事务内切换，失败或中断整体回滚，旧版保持 active。`plate_activations` 留存每次换版的操作人与时间。
- 排队判读在入队时把当时的 `plate_code` 固定进任务载荷；worker 只按载荷里的版本取样本，换版不会让在途任务中途改用另一版。
- 判读单 `cue_readings` 以 `(turn_id, plate_code)` 为键，保存类别、把握、覆盖、版本与依据摘要 `recipe_digest`。换版后的新判读按整版新样本重新计算并**另发一张新单**，旧单原样保留；`GET /scenes/{code}/reading?plate_code=...&turn_id=...` 可回查任一版本，`GET /scenes/{code}` 的课务历史按版本列清每张单和见证，旧判读是「另发」而非「原地覆盖」。
- 同一摆位对同一版重跑/重试：已有判读单时直接返回 `already_scored`，不新增任务、不新增记录，类别和把握不变；入队另有 `jobs.dedupe_key` 唯一索引兜底并发重复提交。
- 见证 `witnessed_views` 同样按 `(turn_id, plate_code)` 记录，只认可当前 active 版本上 `awaiting_witness` 的判读单。
- 分类器按 `(plate_code, 样本指纹)` 在进程内缓存训练结果与参考样本，不可变的样本版每进程只加载、只训练一次。实测 4800 份参考样本：冷训练约 115 ms，缓存后单次判读服务端约 1–4 ms；24 次连续端到端判读（入队→worker→可回读）实测最差约 90–270 ms，满足 1000 ms 上限。

## 教室剧本

1. 12:30 GET /decks/DECK-C26 查七枚课程卡。GET /teaching-cues 查看三类各四份手写参考。
2. 12:40 POST /scenes/SCENE-F02/arrangements 填 placements，每项有 flag_code、left_cm、right_cm。将三枚卡的区间摆在 0–32、24–52、55–82。
3. 12:45 POST /scenes/SCENE-F02/reading，查 GET /jobs/{id}。虽然预计类别 entry 正确，第一和第二枚遮 8 cm，退回摆位。
4. 12:50 改位为 0–22、25–48、53–75，第二次跑任务通过后进入待见证。
5. 13:00 教员向 POST /scenes/SCENE-F02/witness 提交最新 turn_id 和 read_flags。颠倒或沿用旧版都会拒绝。
6. 13:10 GET /scenes/SCENE-F02 查到退回那版及签收那版，台前按签过的可见次序展示。

## 分类

将每枚旗的色、图案、序号以及相邻色对编码成离散词频，DictVectorizer 输入加权平滑参数 0.65 的多项式朴素贝叶斯。置信度要求 0.75。训练数据来自判读单固定的样本版，模型按版本指纹缓存，换版即按新版整版重训。覆盖计算直接用任意两旗的区间相交长度，即使分类匹配也退回遮盖的布局。见证人在独立阅读后提交全顺序。
