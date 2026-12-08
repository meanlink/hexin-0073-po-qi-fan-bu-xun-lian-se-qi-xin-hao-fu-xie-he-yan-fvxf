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

用 POST /auth/login 获取 Bearer 凭证。角色在 core/access.py 与迁移 001，旗色、图章和类别见 catalog.py 与迁移 010/020，见证与退位见 evidence.py 与迁移 030。

## 教室剧本

1. 12:30 GET /decks/DECK-C26 查七枚课程卡。GET /teaching-cues 查看三类各四份手写参考。
2. 12:40 POST /scenes/SCENE-F02/arrangements 填 placements，每项有 flag_code、left_cm、right_cm。将三枚卡的区间摆在 0–32、24–52、55–82。
3. 12:45 POST /scenes/SCENE-F02/reading，查 GET /jobs/{id}。虽然预计类别 entry 正确，第一和第二枚遮 8 cm，退回摆位。
4. 12:50 改位为 0–22、25–48、53–75，第二次跑任务通过后进入待见证。
5. 13:00 教员向 POST /scenes/SCENE-F02/witness 提交最新 turn_id 和 read_flags。颠倒或沿用旧版都会拒绝。
6. 13:10 GET /scenes/SCENE-F02 查到退回那版及签收那版，台前按签过的可见次序展示。

## 分类

将每枚旗的色、图案、序号以及相邻色对编码成离散词频，DictVectorizer 输入加权平滑参数 0.65 的多项式朴素贝叶斯。置信度要求 0.75。覆盖计算直接用任意两旗的区间相交长度，即使分类匹配也退回遮盖的布局。见证人在独立阅读后提交全顺序。
