-- 技能趋势数仓表（M3 Spark 批写入，看板 /api/trends 只读）。
-- 取舍：宽表而非星型。维度只有 周 / 技能 / 方向 三个低基数文本（约 40 技能 × 10 方向 × 十几周，
-- 几千行），拆维表只多一次 join、没有存储或查询收益；若以后维度带属性（技能分组、公司）再拆。
-- 每次批作业在一个事务里整表替换，source 记录来源批次。
CREATE TABLE IF NOT EXISTS skill_trends (
    week         DATE    NOT NULL,              -- 周一（UTC）
    skill        TEXT    NOT NULL,              -- ml-py skills.SKILLS 的规范名
    direction    TEXT    NOT NULL,              -- ml-py classify.CATEGORIES
    new_jobs     INTEGER NOT NULL DEFAULT 0,    -- 该周首次出现的岗位数
    active_jobs  INTEGER NOT NULL DEFAULT 0,    -- 该周在线（被抓到过）的岗位数
    source       TEXT    NOT NULL DEFAULT '',
    computed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (week, skill, direction)
);

CREATE INDEX IF NOT EXISTS skill_trends_skill_week ON skill_trends (skill, week);
