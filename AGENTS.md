## 项目目标
在这个项目下，你要实现一个简单清晰的数据构建管线，将原始的 seed data 封装成独立的 workspace，转交给独立运行在 docker 里面的 claude code agent，完成困难题目的构造


## doc 规范
- 所有的文档必须使用英文。
- 不要把过多细节的东西写入 README.md， README.md 主要用于介绍项目的功能和使用方法，过多的细节应该放在 docs/ 下面。
- 除了 README.md 之外，每一个文档长度不能超过 100 行


## 行为规范
- 开发 task 合成管线的时候，默认使用 harbor 这个 conda 环境，除非用户要求使用其他 conda 环境。
- 非必要不用进行 HASH/SHA 校验（通常情况都不需要 HASH/SHA 校验）。
- 你在这个仓库实现的是任务合成管线，你不应该负责合成任务。
- 要求你做可视化时，默认产出 pdf 而不是 html/svg。
- 当我要求你 git add commit 的时候 请你将更新的内容组织成恰当个数的 commit，尽量不要把所有更新都放在一个 commit 里。每一个 commit message 用 `feat: ` / `fix: ` / `docs: ` / `test: ` / `refactor: ` / `chore: ` 开头，后面跟上简短的描述。
- 合成的机制请你放在 src/machine 下面，测试请你放在 tests/{module-name} 下面
- 初步请你让造题 agent 运行在本地 docker 当中，长期会让你接入 k8s

## 任务合成机理
- 造题 agent 必须在独立的 docker 中完成高度困难的科学任务的合成，你要负责构建合理的 workspace 等机制
- 造题 agent 能够拿到的 seed data 必须包括以下几个方面 
    - 标志性的 terminal bench science 题目 /data/jiangdazhi/paper-card-to-task/reference/duan-thesis
    - 一篇原始论文和对应的论文卡 类似 /data/jiangdazhi/paper-card-to-task/papers-std/cluster-aerospace-engineering/aerodynamics-cfd

- 造题 agent 能够看到的 workspace 结构基本如下所示

```
/workspace/
├── .claude/skills/
├── seed/
│   ├── paper/
│   │   ├── paper.pdf
│   │   └── paper-card.md
│   └── reference/duan-thesis/
├── work/          # 草稿、页面提取、推导和试验
└── output/task/   # 启动时为空，最终交付
```

- 为了便于造题 agent 能够快速开始造题，不要被类似安装依赖等问题干扰，你得为造题 agent 默认安装足够通用的基础环境
- 你必须要将给到造题 agent 的 prompt 维护在 prompts/paper-to-task.md 当中 便于我快速审查