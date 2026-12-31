# 冻结集规则选测基线

输入：`data/test_registry.json`、`data/eval_cases_frozen.json`；选择器：`RuleBasedTestSelector`。
集合指标按去重后的测试 ID 计算；分母为零时记 0.0。Micro 汇总交集与集合大小，Macro 取逐条平均。
本报告只运行选测规则；图门禁未执行时 `verdict` 与 `regression_passed` 为 `null`。
冻结集故障样例 3 条的期望 ID 均经加载器核验为已启用资产。

| case_id | expected | selected | precision | recall | f1 | exact_match | verdict | regression_passed |
| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| frozen-01-gesture | stub.gesture_json | stub.gesture_json | 1.000 | 1.000 | 1.000 | true | null | null |
| frozen-02-smoke | ayakocat.smoke.initialization | ayakocat.smoke.initialization | 1.000 | 1.000 | 1.000 | true | null | null |
| frozen-03-core-tick | ayakocat.initialization.core_tick | ayakocat.initialization.core_tick | 1.000 | 1.000 | 1.000 | true | null | null |
| frozen-04-config | ayakocat.initialization.config_defaults | ayakocat.initialization.config_defaults | 1.000 | 1.000 | 1.000 | true | null | null |
| frozen-05-timeout | stub.gesture_json | stub.gesture_json | 1.000 | 1.000 | 1.000 | true | null | null |
| frozen-06-test-failed | ayakocat.initialization.core_tick | ayakocat.smoke.initialization | 0.000 | 0.000 | 0.000 | false | null | null |
| frozen-07-bad-json | stub.gesture_json | stub.gesture_json | 1.000 | 1.000 | 1.000 | true | null | null |
| frozen-08-combined | stub.gesture_json, ayakocat.initialization.core_tick, ayakocat.initialization.config_defaults | ∅ | 0.000 | 0.000 | 0.000 | false | null | null |

| 汇总 | precision | recall | f1 |
| --- | ---: | ---: | ---: |
| Micro | 0.857 | 0.600 | 0.706 |
| Macro | 0.750 | 0.750 | 0.750 |

Exact Match 率：0.750（6/8）。
