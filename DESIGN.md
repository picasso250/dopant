# Dopant (formerly Dopant / 契) — Language & Compiler Design

> **契（契约与静态护栏）· 器（全自动 AI 时代的原生利器）**

`dopant` 是一门以 **[yi-lang](../yi-lang/README.md)** 为零依赖双端原生种子起步、从第一性原理面向 **AI Agent 全自动编码闭环** 设计的静态类型系统与通用编程语言。

它吸收了 **Go 的极简显式与秒级编译**、**ML/Rust 的 Tagged Union 与无 `null` 护栏**，以及 **yi-lang / epic-lang 的单文件零依赖双端原生自举能力**。

---

## 1. 设计宪章（North Star）

人类设计语言追求“少敲字”；AI 写代码不怕敲字，最怕**隐式魔法、远距离上下文耦合、以及慢/模糊的错误反馈**。`dopant` 严格遵守九条设计原则：

1. **极致显式，零魔法（Explicit over Magic）**
   无隐式有损整数转换、无继承链、无宏/元编程、无隐式全局可变状态、无异常机制。**影响行为的一切，要么源码可见，要么可查且答案唯一，要么登记在案。三者之外，即为缺陷。**
2. **编译期即裁判（Verifier-First）**
   彻底移除 `null`，用带负载的 `enum`（Tagged Union）+ 穷尽 `match` 在编译期堵死空指针与漏判错误。
3. **高局部性（High Locality）**
   **最小化正确理解、修改和推理任意一段代码所需的上下文（Minimum Necessary Context）。** 局部行为应尽可能由局部代码及显式契约决定；必要的外部依赖应可追踪且答案唯一，局部修改不应要求同步修改无关代码。高局部性不等于高模块化，也不以文件长度、函数长度或抽象层数衡量。包组织、显式 `import` 与 `pub` 等机制均须接受这一原则的检验，而不是这一原则的定义。
   *Minimize the context required to correctly understand, modify, and reason about any piece of code.*
4. **毫秒级自包含反馈闭环（Fast & Self-Contained Feedback）**
   单文件原生编译器，内置汇编器与 PE/ELF 输出，默认 `dopant check` 通过即输出极简 `OK`（退出码 `0`），报错即以**高密度自包含文本**一次性输出全部独立错误（原样源码行 + `at:` 精确出错片段 + 关联类型/函数/枚举 `def:` 声明 + `hint`，摒弃对 BPE 分词器不友好的二维空格 `^^^` 对齐），让 AI 无需额外 `read_file`/`rg` 即可一轮修净；同时保留 `--error-format=json` 供外部脚本/工具按需接入。
5. **低语料税 + 自回归友好（Minimal Orthogonal Core & Progressive Commitment）**
   同一件事尽量只有一种标准写法，保持整份语言规范可压缩在 **≤ 4,000 tokens** 的 `docs/AI_SPEC.md` 内。不发明高语料税的外星语法，而是从既有高语料语法中精挑细选最顺应 Transformer 从左到右逐步决策（Stop-and-Think）的组合——前导关键字（`fun`/`type`/`enum`/`let`/`ret`/`match`/`import`/`pub`）、先名后型（`a: i64`）、后置返回类型（`fun add(...): i64`）与分步显式返回（`err value`），在零语料税前提下最大程度减轻生成时的前瞻规划与注意力负担。
6. **端到端优先，验证集成边界（End-to-End First）**
   AI-First 的工作假设是：在局部上下文充分、契约明确时，AI 更擅长一次正确生成局部实现；相对更容易在跨文件、跨模块、跨进程及外部系统的组合中出错。这是待实证检验的设计假设，而非所有模型和任务的普遍定律。因此测试预算优先投入真实集成与端到端场景：阅读实现以发现薄弱路径（白盒设计），执行完整工作流，以可观察行为验收；不默认逐函数编写单元测试或追求覆盖率。局部高风险算法、必要不变量和难以通过 E2E 验证的边界仍可做针对性测试。

7. **确定性优先于概率性判断（Deterministic over Probabilistic）**
   对能够明确表达且具备可靠、低成本机械判定方式的规则，优先用语言与类型系统、编译器、自动化测试、运行时契约或工具链强制执行，而不是依赖 Agent 阅读和遵守提示词。优先让非法状态不可表达，其次尽早拒绝错误、验证真实行为并使运行时故障可见；仅将无法可靠机械化的决策交给 Agent 判断。工程护栏应与风险和维护成本相称，不为自动化而自动化；Dopant 自身的开发同样遵守此原则。
   *Enforce mechanically checkable rules through language, compiler and tooling rather than relying on agent judgment.*

8. **标准库缝合，复用预训练知识（Standard Library Convergence）**
   如果一项通用功能已经是主流成熟语言标准库的共同能力，Dopant 的 `std/` 也应提供。优先从既有标准库中选择最合理且为 AI 所熟悉的模块组织、函数命名、参数顺序与语义契约；不要为了独特性单独发明 API。若既有设计都不够合理，仍应保留至少一种常用、可识别的接口，并可通过额外的 `pub` API 提供更合理的设计，两者尽量共享实现，不以新接口取代熟悉的入口。适配 Dopant 的命名风格、显式类型和错误模型，不照搬违反安全护栏的隐式行为；无法保持熟悉契约时，应明确记录差异，而非让同名函数悄悄改变含义。共同能力是默认建设目标，不要求一次实现所有语言标准库的并集；确有平台、语言原则或维护成本限制时记录原因。衡量标准是 Agent 能否利用已有知识直接正确调用，减少查文档、猜测和重复实现。
   *Reuse pretrained knowledge through familiar standard-library capabilities, names, signatures and semantics. Preserve a conventional entry point even when offering a better public API.*

9. **可预测的编译成本（Predictable Compilation）**
   AI Agent 会频繁调用编译器，编译成本是整个开发闭环的成本，而不仅是最终构建的成本。优先选择具备可解释、可预估的工作量与资源消耗的语言机制；不为少量语法便利引入无界组合搜索、复杂全局推断或潜在指数级的编译期分析。新增特征须评估最坏情形，必要时采用显式限制、确定性资源预算和对抗性测试；不能通过静默放宽正确性检查换取速度。保留熟悉语法带来的预训练收益，通过精确诊断纠正负迁移，不承诺与其他语言的全部语义兼容。例如现阶段保留扁平 match、穷尽性检查与显式负载绑定，不引入递归模式匹配；嵌套结构使用显式比较或多层 match。此原则是演进约束，不是现有编译器全路径复杂度的形式化证明。
   *Prefer predictable compilation cost. Avoid unbounded combinatorial search for syntactic convenience; teach supported alternatives through precise diagnostics.*

---

## 2. 项目定位与自举模型

- **仓库路径**：`C:\Users\MECHREV\projects\dopant`
- **源码后缀**：`.dp`；**CLI 命令**：`dopant`
- **起步底座**：从 `yi-lang` 迁出干净的纯 Python `stage0/` + 自举 `src/` + `runtime/`。
  - **零外部工具链**：无 GCC、无 LLVM、无 NASM、无 MSVC、无 `ld`、无 `libc`。
  - **双端原生交叉编译**：单文件 `dopant.exe` / `dopant` 原生直出 Windows PE32+ 与 Linux 静态 ELF64。Windows PE 默认启用 ASLR（DYNAMIC_BASE/HIGH_ENTROPY_VA）和 NX，绝对符号地址生成 DIR64 基址重定位；Linux ELF 布局不变。
- **单活跃主线 + 直接源码自举**：
  - 现行自举由 `bootstrap/seed.py` 解释执行当前编译器源码的受支持子集，生成原生 Gen1；Gen1 编译当前源码生成 Gen2，并要求字节相等。`verify.py --cold` 进一步验证 Gen2 == Gen3。日常构建可复用经哈希检查的本地原生编译器，失败或不一致时回退冷启动。现行详细契约以 `docs/STAGE2.md` 为准；旧冻结桥梁仅保留于 Git 历史。
  - `tests/metrics/stage2.py` 从实际 Git 提交树统计每次提交的 Stage 2 源码、运行时和 `AI_SPEC.md` token；源代码减少与功能正确性必须分开衡量。

---

**局部错误责任原则（Stage 2）**：只恢复属于本地职责的错误，其他错误必须保持原始名义类型、负载、消息并自动向上传递。`foo()? { ErrorType.Variant(x) => fallback }` 只对开放 `!T` 生效，禁止隐式万能 catch；普通 `foo()?` 保持原样传播语义。程序员/AI 无需知道整个底层错误全集。

## 3. 语言核心设计

### 3.1 基础类型与显式转换

| 类型 | 说明 |
| --- | --- |
| `bool` | 严格布尔类型（`true` / `false`），`if` / `for` 条件必须为 `bool` |
| `i64`, `i32`, `u8`, `u16`, `u32` | 默认整数 i64；允许无损拓宽 u8 → u16 → u32 → i64、u8/u16 → i32 → i64，禁止隐式窄化。范围内字面量可按上下文定型（i32 支持负字面量）；显式 uN(x) 取低 N 位，i32(x) 取低32位并符号扩展。普通整数运算结果 i64。暂无其他整数宽度。 |
| `f32`, `f64` | **M7 已实现**的 IEEE 754 binary32 / binary64 浮点，标量 SSE2 运算、显式数值转换、NaN/Inf/有符号零；无隐式整数↔浮点或 `f32`↔`f64` 转换。 |
| `str` | 不可变字节切片视图（不保证结尾 NUL；FFI 边界使用显式 `ffi.cstr(s)`（`import "std/ffi"`，返回调用方持有的 NUL 结尾 `list[u8]`）） |
| `list[T]` | GC 管理的动态数组，下标访问带运行期越界检查（彻底告别 `T[]` 后缀歧义） |
| `map[K, V]` | GC 管理的内置哈希表（键 `K` 限不可变、可哈希值类型；浮点数及含浮点的组合类型不可作键；查找返回 `option[V]`） |
| `option[T]` | 内置可选类型（`some(v)` / `none`），与 `T` 严格区分 |
| `result[T, E]` | 内置结果类型（`ok(v)` / `err(e)`），用于显式可恢复错误 |
| `type Name { ... }` | GC 管理的命名结构体（引用语义，永远非空） |
| `enum Name { ... }` | 带负载的代数数据类型（Tagged Union，值/引用语义统一） |
| `fun(A, B): R` | 结构化一等函数与值捕获闭包（M4） |
| `void` / `never` | 无返回值 / 发散底类型（如 `exit`、`panic`） |

> **命名与语法正交规则**：所有内置原语与内置容器/组合类型**一律小写**，且全部统一采用 `name[Args...]` 结构（`list[T]`、`map[K, V]`、`option[T]`、`result[T, E]`）。它们都是内置 prelude 预定义类型名，**不增加任何词法关键字**；用户自定义的 `type` / `enum` 习惯用大驼峰（如 `Item`、`IoErr`），一眼分清内置与用户类型。符号 `?` 在整门语言中只保留唯一含义：**错误传播**。

### 3.1.1 语义契约表：相等、哈希键、复制与泛型分档

- **值相等（Comparable）与哈希键（Hashable Key）严格分离**：
  - **可比较（`==` / `!=`）**：标量、`str`、无函数/无 `map` 字段的 `enum`、`option[T]`、`result[T, E]` 以及值语义/无环结构体支持值相等（纯操作、零副作用、不可被用户重载）；禁止对 `void` 做比较。
  - **可作 `map[K, V]` 键（Hashable）**：首版严格限定为**不可变值类型**（整数、`bool`、`str` 及仅含上述不可变字段的 `enum`）。**禁止可变 `type` 结构体或 `list[T]` 作为 `map` 键**，从根源消灭“插入后修改键字段导致哈希漂移”的暗坑。
- **泛型分档策略**：
  - **M0–M3（档位 1，仅内置四件套）**：语言内置 **`list[T]`、`map[K, V]`、`option[T]`、`result[T, E]`** 四个最高频容器/组合子，不做用户自定义泛型。既能覆盖 95%+ 实际业务与编译器开发，又把编译器和 AI 心智复杂度压在极低甜点。
  - **M4+（档位 2，按需极简泛型）**：若写标准库/通用数据结构确有刚需，再引入极简参数多态（`type Queue[T]` / `fun swap[T]`），沿用同一套 `[...]` 语法，仅支持简单单态化。
  - **永不做（档位 3）**：不做 C++/Rust/TS 级复杂 Trait 约束、关联类型、协变逆变或条件类型体操。

**2026-12-05 · 档位 2 v0 已落地（显式单态化）**：支持用户自定义 `type Box[T]` 和 `fun identity[T](x: T): T`；调用必须写具体类型实参，如 `Box[str]`、`identity[i64](42)`。编译期按实际用到的具体类型克隆 AST，再交给现有静态语义检查和原生代码生成；相同的实例只生成一份，递归与跨包实例化受到同样的静态检查。复杂度上限为每次编译 256 个实例。不做隐式类型实参推断、Trait/接口约束、动态泛型派发、泛型方法、泛型 `enum`、泛型函数体内新建的闭包；普通闭包可以调用泛型函数。模板在被实例化时按具体类型检查，未实例化的模板不生成机器码。

### 3.2 彻底去 `null` 的三条规则

1. **禁止未初始化变量**：`let x = expr` 必须立刻给出初始化表达式。
2. **禁止空壳结构体**：移除 `yi-lang` 的 `new Type`。结构体必须通过全字段字面量构造，少填或多填字段直接编译报错：
   ```dopant
   type Item {
       label: str
       value: i64
   }

   let item = Item {
       label: "step 1",
       value: 10,
   }
   ```
3. **容器安全初始化**：
   - 空列表：`let xs: list[Item] = []`（随后 `push(xs, item)`）；
   - 预填充列表：`list_fill(n, init_val)`（如 `list_fill(16384, 0)`、`list_fill(n, u8(0))`、`let slots: list[option[Item]] = list_fill(n, none)`），确保每个槽位都有合法初值，永不造出空指针。

### 3.3 带负载 `enum`（Tagged Union）与穷尽 `match`

支持无负载（unit）与带负载变体，`enum` 统一采用 **GC 管理的堆对象引用表示（`{ tag: i64, payload... }`）**，因此递归定义（如 `Expr.Add { lhs: Expr, rhs: Expr }`）天然拥有有限尺寸，无需手动装箱。`match` 编译期强制穷尽，函数体仍遵循统一显式 `ret`：

```dopant
enum Expr {
    Int(i64)
    Str(str)
    Add { lhs: Expr, rhs: Expr }
}

fun describe(e: Expr): str {
    ret match e {
        Expr.Int(n) => "int:" + str(n)
        Expr.Str(s) => "str:" + s
        Expr.Add { lhs, rhs } => "(" + describe(lhs) + "+" + describe(rhs) + ")"
    }
}
```

- 漏写任意变体 → 编译报错；
- 写出不可达重复分支 → 编译报错；
- 支持 `_ => ...` 通配符，但在非必要场景鼓励穷尽列举，以便新增变体时编译器自动定位所有需要同步修改的位置（极利于 AI 重构）。

### 3.4 可选值 `option[T]` 与显式错误 `result[T, E]`

- **可选值 `option[T]`**：
  ```dopant
  type Node {
      val: i64
      next: option[Node]
  }

  let tail = Node { val: 42, next: none }
  let head = Node { val: 1, next: some(tail) }

  match head.next {
      some(n) => print(str(n.val))
      none => print("end")
  }
  ```
- **错误处理 `result[T, E]` + 显式传播 `?`**：
  无 `try/catch` 异常。所有可能失败的 IO/解析函数返回 `result[T, E]`；底层库推荐使用强类型 `enum` 错误，上层业务/CLI 可直接使用轻量 `result[T, str]`，跨层错误类型转换一律显式（不做 Rust 式 `From` Trait 隐式转换）：
  ```dopant
  enum IoErr {
      NotFound(str)
      PermissionDenied(str)
      ReadFailed(i64)
  }

  fun load_config(path: str): result[str, IoErr] {
      let raw = read_file(path)?   // 若为 err(e)，立即返回 err(e)；若为 ok(v)，解包为 v
      ret ok(str(raw))
  }
  ```
- **不可恢复错误**：越界、除零、显式 `panic("msg")` 立即打印结构化位置并退出非零状态码（无静默 UB）。

### 3.5 控制流、接收者方法与语法风格

- 保持无分号（换行断句）、`{}` 块、`if` / `for` 条件不加括号。
- **Go 风格的接收者方法（无继承、无重载）**：
  允许在**定义该类型的同一个包内**为 `type` / `enum` 关联静态分发方法（禁止跨包追加方法、禁止方法名与字段名冲突、内部汇编符号按 `(pkg, type, method)` 唯一编码避免与普通函数冲突），无虚表、无隐式 `this`，便于 AI 按类型聚合发现可用操作：
  ```dopant
  fun (p: Parser) peek(): Token {
      ret p.tokens[p.pos]
  }
  ```
- 带函数体的函数、方法和闭包可以省略返回类型，此时固定为 `void`（不是类型推导）；显式 `: void` 等价。函数类型及无函数体的 extern/asm 声明仍须显式声明返回类型。
- 函数体采用**显式 `ret`**（单义直白，降低 AI 混淆隐式尾返回值与语句的可能）；`match` 分支与三元/表达式 `if` 直接产出值。
- 循环：`for cond { ... }`、整数半开区间 `for i in 0..n { ... }` 与集合遍历 `for x in collection`（`list[T]` / `view[T]` / `str`），支持 `break` / `continue`；`in` 为上下文词，不是词法关键字。
- 突破 `yi-lang` 的 4 参数限制，支持任意数量函数参数（Windows x64 / System V 统一内部调用约定，外部 FFI 边界按目标 OS ABI 适配）。

### 3.6 模块与可见性（文件或目录）

- **一种模块，两种物理形式**：无扩展名的 `import "path/name"` 查找 `path/name.dp` 或 `path/name/`；两者同时存在报 E0505，不存在报 E0502。目录模块仍包含其直接子文件中符合目标平台的非测试源码；一个源文件不能同时属于两个模块。单文件入口使用 `dopant build main.dp`；构建目录仍按目录模块的成员规则，不自动剔除已导入的文件。禁止循环依赖。
- **显式导出**：默认包内私有，加 `pub` 对外可见（比 Go 首字母大小写规则更显式、无歧义）。
- **显式导入**（默认直接用逻辑路径末段作包名；仅在引入两个同名模块冲突时使用 `as` 消歧，不鼓励为省字做无意义缩写）：
  ```dopant
  import "std/fs"
  import "lexer"

  pub fun run(path: str): result[void, fs.IoErr] {
      let data = fs.read_file(path)?
      let toks = lexer.scan(data)
      ...
  }
  ```

#### 第三方源码包：`dopant.json`（M11，离线解析已实现）

- `import "std/net"` 始终是随附标准库；`import "./local"` / `import "../lib"` 是显式本地路径。
- 其他裸路径保持已有本地查找顺序；**仅在该作用域的 `dopant.json` 中有相同短名登记**时才解析为外部依赖。若本地模块也存在，报 `E0505`，不设静默覆盖优先级。明确使用 `./local` 可选择本地。依赖仓库根仍为缓存目录，子模块同样支持单文件或目录。
- 项目根 `dopant.json` 是严格 JSON，只允许 `deps` 映射，每项仅允许 `repo` 与 `rev`：
  ```json
  {"deps":{"http":{"repo":"github.com/example/qi-http","rev":"0123456789abcdef0123456789abcdef01234567"}}}
  ```
- `repo` 是不含 `..`、反斜杠与特殊字符的域名路径；`rev` 是完整小写 40 位十六进制 Git commit。源码写 `import "http"` 或 `import "http/router"`；仓库来源与版本**只写在配置里**，不写进 `.dp` 文件。
- 读取缓存默认 `<项目根>/.dopant/pkg/<repo>@<rev>/`；可通过 `--pkg-cache PATH` 指定共享缓存根。`dopant check/build/test/doc` **只读本地源码，永不调用 Git 或联网**；缓存缺失报可执行的诊断。`dopant fetch [--pkg-cache PATH]` 已实现：在含 `dopant.json` 的项目根目录调用外部 Git，经 HTTPS 获取指定 SHA；递归读取依赖自己的 `dopant.json`，精确版本冲突则报错。下载中使用 `.dopant-incomplete` 标记，失败可重试；`check/build/test/doc` 拒绝未完成缓存，始终离线。已有 Git 缓存验证 HEAD commit；用户手工填充的非 Git 缓存仍由使用者自行保证内容可信。
- 被导入的外部仓库有自己的 `dopant.json` 作用域；其中裸包名不继承调用者别名。本地目录只在对应仓库内解析。传递依赖精确到 commit；同一 `repo` 遇不同 `rev` 时明确报冲突，不自动选择或求解 SemVer。
- 包与可见性机制保持不变；这不是新的语言关键字或构建脚本机制。不执行任何第三方安装钩子。

### 3.7 一等测试与轻量契约

- **测试策略**：落实设计宪章第 6 条。编译器回归优先通过公开 CLI（check/build/run/test/doc/fmt）、真实源码、诊断与原生执行结果验证；鼓励独立预言机、差分与属性测试。标准库优先验证公开 API 与真实组合，不绑定私有实现结构。
- **一等测试块**：`test` / `dopant test` 是通用原生测试机制，不是专门的单元测试框架。测试可跨文件、跨包调用真实模块、执行完整工作流并检查最终结果；测试范围由用例决定，不由语法决定。测试块可直接写在源码或 `*_test.dp` 中，常规 `dopant build` 自动剥离。下面是跨模块集成示例：
  ```dopant
  import "std/encoding/base64"
  import "std/crypto/sha256"

  test "decode then hash" {
      let payload = base64.decode("YWJj") ?? panic("decode failed")
      assert(sha256.hex_digest(view(payload)) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
  }
  ```
- **轻量契约（M4，M9.2+ D 语法更新）**：当前在函数体前的函数头声明 `pre` / `post`（原 M4 写法为 `requires` / `ensures`；迁移时编译器给出 E0114），使用运行期自动插桩，并保留静态/SMT 检查扩展口：
  ```dopant
  fun slice(s: str, start: i64, end: i64): str
      pre start >= 0 && start <= end && end <= len(s)
  {
      ...
  }
  ```

---

## 4. 面向 AI Agent 的编译器与 CLI 契约

单一可执行文件 `dopant` 承载全部工作流，不依赖外部构建脚本：

```text
dopant check  [--error-format=text|json] <path>   # 毫秒级只检不编，核心 AI 反馈环
dopant build  [--target windows|linux] [-o out] [--asm out.asm] <path>
dopant run    <path> [-- args...]
dopant test   [--filter name] [--error-format=text|json] <path>
dopant fmt    [--check] [--stdout] <path>          # 单一标准格式，消除代码风格熵
```

### 4.1 多错误恢复 + 自包含诊断输出

编译器前端（`lexer` / `parser` / `sema`）**不得遇到第一个错误就 `exit(1)`**，应尽量恢复并在单次 `dopant check` 中返回所有独立错误。

AI 读文本比读 JSON 更省 token 也更自然，真正决定 AI 修复轮数的不是“是不是 JSON”，而是**诊断是否自包含（能否省掉多余的 `read_file`/`rg` 工具调用）**：

- **通过**：`dopant check` 仅输出 `OK`（退出码 `0`），对 AI、CI 与 RL 零噪声。
- **失败（默认文本格式）**：每个错误自包含原样源码行（可直接用于搜索替换）、`at:` 精确出错片段（一维精确锚定，彻底摆脱 `^^^` 在 BPE 分词器下的空格对齐失真与 token 浪费）、`expected/found`、关联的 `def:` 声明（结构体字段、函数/方法签名、枚举完整变体形态）以及 `hint`，默认上限 15 条（超出折叠为 `... and N more error(s)`）：

```text
error[E0204] broken.dp:13:13: missing field 'label' in 'Item' literal
  13 |     let a = Item { value: 10 }
  at: Item
  expected: label: str, found: missing
  def: type Item { label: str, value: i64 } (broken.dp:1)
  hint: add 'label: <str>' to the literal
```

- **可选脚本接口（`--error-format=json`）**：供外部脚本、统计工具或编辑器集成使用，包含字段 `code`、`severity`、`file`、`line`、`col`、`end_col`、`message`、`expected`、`found`、`def`、`hint`。

### 4.2 上下文友好规范（`docs/AI_SPEC.md`）

仓库始终维护一份机器精炼版的 `docs/AI_SPEC.md`（硬上限 **≤ 4,000 tokens**），涵盖完整语法、内置函数、常见错误码与 5 个惯用范例，作为任何 AI Agent 写 `dopant` 的标准注入提示词。

---

## 5. 编译器管线与双端 GC 运行时

### 5.1 编译器管线（2026-12-09）

`source → lexer → parser → AST → Mono → Sema → Typed IR → Codegen → asm → PE / ELF`

- Parser、Mono、Sema 使用可变 AST。类型检查可以写回类型、绑定及降低后的操作；不以 AST 不可变为目标。
- 编译模式下，Sema 每检查完一个函数，就将其函数体和契约降低为独立的 `IrFunction`，并解除 AST 对已消费函数体的引用；闭包按原有顺序在语义分析结束时转换。测试体按筛选条件生成 IR，测试运行器直接构造 IR。`dopant check` 和 `dopant lint` 不生成可执行 IR。
- `compile_ir_to_exe`、代码生成、后端遍历及 DCE 只接收独立的 IR 可执行节点。已解析声明元数据仍然共享。降低阶段穷尽处理节点类别，拒绝未解析类型、缺失必要操作数和未降低的布局查询；后端不再猜测表达式类型。
- IR 是类型化树形表示，不是 SSA；AST 和 IR 内部仍有扁平标签及可变字段，并非所有非法状态都不可表达。
- 选择逐函数转换而非逐节点附加 IR：共同输入的 PE/ELF 输出逐字节一致；Windows 六轮对照实验峰值工作集由 187.31 MiB 降至 167.72 MiB，Build 中位数由 844 ms 升至 894 ms。逐节点方案性能更差，未合入。详见 [实验记录](experiments/typed-ir.md)。

原则：允许可变性，约束非法状态，隔离阶段职责。依据实际验证和成本选择表示形式，而非追求阶段纯洁性。

### 5.2 双端可移植自动 GC（吸收 `epic-v4` 实战设计）

采用**单线程、保守式、非移动 Mark-and-Sweep GC**，将算法与 OS 原语彻底解耦：

- **可移植核心 (`runtime/gc.asm`)**：
  - 8 / 16 / 24 / 32 字节小对象 Slab（64 KiB 页按需 commit + 空闲链表）+ 大对象侧表；
  - 起始触发阈值 8 MiB，后续自适应 `max(8 MiB, 2 * live_bytes)`；
  - 入口记录 `_gc_stack_high`，触发时保守扫描栈帧与注册全局根（内部 argv，无用户可变全局根），精确基址匹配，对象永不移动。
- **极简 OS 适配层**：
  - `runtime/windows_os.asm`：`VirtualAlloc` / `HeapAlloc` / `HeapFree`（通过 `kernel32.dll`）；
  - `runtime/linux_os.asm`：`mmap` / `munmap` raw `syscall`（零 `libc`）。
- **无手动 GC API**：不暴露 `free`、`gc()` 或终结器，保持内存模型简单可预测。

### 5.3 核心值布局

- 普通 `type` 对象的字段按声明顺序自然对齐：u8/bool 1B，u16 2B，i32/u32/f32 4B，其余现有标量和托管引用 8B。尾部补齐到最大字段对齐；空结构体逻辑大小 0、对齐 1，GC 实际分配可更大。结构体仍为引用语义，嵌套结构体字段是 8B 引用而非内联。枚举负载、调用槽位仍为 8B；list[u8/u16/u32/i32] 元素紧密存储（1/2/4/4B），view 与裸 data 下标使用相同步长。
- `sizeof(T)`、`alignof(T)`、`offsetof(T, field)` 为编译期 i64 查询，适用于普通结构体（包括具体泛型实例）；前两者也接受现有数值及 bool 标量。结构体大小指对象负载而非引用大小或 GC 槽大小。 `ptr(obj)` 可取普通结构体负载基址，遵守裸指针生命周期契约。

- `str`（16B 不可变描述符）：`{ data: &u8, len: i64 }`，切片 `s[start..end]` 通过 `_str_slice` 拷贝出独立不可变字节，不产生 GC 内部指针。
- `list[T]`（24B）：`{ data: &T, len: i64, cap: i64 }`。
- `view[T]`（24B 零拷贝只读视图）：`{ owner: &descriptor, len: i64, start: i64 }`。`view(list)` 和 `view(str)` 分配描述符、不复制元素；`view(view)` 原样返回。owner 为原始 list/str 的精确描述符基址。固定区间跟随 owner 扩容及元素修改；访问检查 view 与 owner 当前长度，缩短导致的越界失败。重新切片保留 owner，叠加 start。`str[a..b]` 仍复制为 str。
- `enum` / `option[T]` / `result[T, E]`（固定堆/值描述符）：`{ tag: i64, payload... }`（初期优先简单统一与零 Bug，后续再考虑将非空指针 `option[T]` 优化为 0-tag niche）。

---

## 6. 明确的非目标（Non-Goals）

为防止语言膨胀、抬高 AI 幻觉率与维护成本，以下特性明确**不做**：

- 不做 `null` / 未初始化引用；
- 不做异常（`try`/`catch`/`throw`）；
- 不做面向对象继承、方法重载、自由运算符重载（相等比较由内置结构 `==`/`!=` 解决，方法仅提供无继承的静态接收者方法）；
- 不做宏系统 / 复杂模板元编程 / 重型泛型类型体操；
- 不做 Rust 级借用检查器 / 生命周期标注；
- 不依赖外部 C 编译器、LLVM、NASM、系统链接器或 `libc`；
- 不维护多代历史编译器目录树。

---

## 7. 分阶段实施路线图（Milestones）

每个里程碑必须满足：**全量 e2e 测试通过 + Win/Linux 双端编译通过 + `gen2 == gen3` 字节级不动点**。

| 阶段 | 核心目标 | 验收标志 |
| --- | --- | --- |
| **M0：种子起仓** | 从 `yi-lang` 复制纯净底座至 `dopant`，重命名为 `.dp` / `dopant`，建立 `dopant build` 子命令与 LF/CI 契约 | 双端编译通过，`gen1 == gen2` 不动点，耗时 < 0.3s（已完成） |
| **M1：AI 裁判闭环** | 拆出独立 `sema.dp`；严格 `bool`；支持多错误收集；实现 `dopant check`（文本 / JSON）与一等 `test` / 原生 `dopant test` | 单次精准收集独立错误，原生 `dopant test` 闭环跑通（已完成） |
| **M1.5：信任链加固** | `sema` 唯一 `binding_id` 与 `resolved_type` 打通后端；`list[T]` 直接下标 + 越界检查；通用列表头布局；独立 `<error>` 哨兵；`write_file` 失败检测；`dopant test` 防 `exit(0)` 假绿/独占临时文件/跨目标拦截；无损 UTF-8 JSON 转义；O(N) 词法缓冲；落盘 `docs/AI_SPEC.md` | Codex 评审指出的全部 P0/P1 与闭环断点均由回归测试锁死，不动点持续成立（已完成） |
| **M2：去 `null` + Tagged Union + 自包含诊断** | 全字段结构体字面量构造、`let x: T = expr`、`[]` 空列表；带负载递归 `enum`（堆引用布局）+ 穷尽 `match`（表达式与语句）；`option[T]` 与 `result[T, E]` + `?` 传播；按需递归结构 `==`/`!=` 与接收者方法；自包含文本诊断（源码行 + `at:` 精确片段 + `def:` 声明 + 15 条截断） | `tests/m2/run.py` 全绿，漏字段、漏分支与错误传播均在 `dopant check` 输出自包含诊断并拦截，自举不动点持续成立（已完成） |
| **M3：局部性 + 内置 `map` + 双端 GC** | 实现 Folder-as-Package 模块系统（`import` / `as` / `pub`，含循环依赖与可见性校验）；内置不可变键哈希表 `map[K, V]`（`{}`、`set`/`get`/`has`/`del`/`keys`/`len`，拒绝可变键 `E0316`）；落地双端可移植保守式 Mark-and-Sweep GC（8 档 8–256B Slab + 大对象 `HeapAlloc`/`mmap` + 无符号指针边界 + 全寄存器压栈） | `tests/m3/run.py` 全绿：180+ MiB 压力峰值工作集 12.5 MiB 且活环/切片/map 零误收；跨包编译、可见性 `E0504` 与循环导入 `E0501` 全部生效；`gen1 == gen2` 字节不动点成立（已完成） |
| **M4：实用化与 AI 压测** | 突破 4 参数限制；不可变切片 `str`/`list[T]`；值捕获闭包；轻量 `pre`/`post`；按需评估档位 2 极简泛型；基于 `docs/AI_SPEC.md`（≤ 4k tokens）用真实 Agent 零样本端到端写程序压测 | 仅喂 `AI_SPEC.md`，Agent 借助 `dopant check` + `dopant test` 一次任务交付可运行 Win/Linux 双端原生程序 |

M4.1（已完成）：普通函数与方法取消 4 参数上限；`view[T]` 与 `x[start..end]`（可省略端点，视图保存缓冲区精确基址）；运行期 `pre` / `post`；`enum` 元组与结构变体的 `u8` 负载截断。

M4.2（已完成）：一等函数类型 `fun(A, B): R` 与值捕获闭包。捕获是创建时的只读快照（禁止给捕获名重新赋值，`E0317`）；函数类型不可比较（`E0313`）、不可作 `map` 键（`E0316`）。命名函数与跨包 `pub fun` 自动包成 0 捕获闭包，运行期与闭包共用 `{ fn_ptr, captures... }` 布局和 `call r10` 间接调用（第 0 参为 env 指针）。编译器源码与 `stage0/` 不使用闭包语法。

M4.2.1 / M4.3（已完成）：禁止隐式有损 `i64 -> u8` 窄化并新增显式 `u8(x)` / `i64(x)` 与 `0..255` 字面量上下文定型；新增安全预填充内置函数 `list_fill(n, init_val)`，将编译器 `AstExpr` 自递归字段收敛为 `kids: list[AstExpr]`，并从 `stage0/` 与自举编译器 `src/` 全仓彻底移除 `new` 关键字（全语言收敛为 17 个纯净关键字，零 `null` 后门，零隐藏自举开关）。这段属于 M4 当时的阶段记录；档位 2 的显式单态化在 2026-12-05 已实现，见 3.1.1。

---

## M5.1 · JSON 解析器零样本反馈

- `match` 分支支持单条赋值或 `ret`、`break`、`continue`。表达式 `if` 必须有 `else`，支持 `else if`。分支若在所有路径离开当前位置，可以与任意结果类型合并。穷尽分支均返回时，函数满足显式返回检查。
- 列表 `[a, b]` 和映射 `{k: v}` 支持跨行和尾逗号，按源码顺序求值。上下文决定元素、键和值的类型，缺少上下文时从首个元素或键值对推断。空容器仍需上下文。映射延用不可变键约束，重复键由后值覆盖。
- 整数目标支持 `+= -= *= /= %= &= |= ^= <<= >>=`；浮点支持 `+= -= *= /=`，`str` 支持 `+=`。左侧对象与下标只求值一次。对 u8/u16/u32/i32 目标，右值必须为整数，先以 i64 运算再写入对应低 8/16/32 位（i32 按有符号值读取）；移位计数 0..63，除零仍是运行期错误。普通二元整数表达式仍返回 `i64`，普通赋值的显式窄化规则不变。生成代码在分配期间将活跃对象保存在栈槽中；列表右值求值后再次检查下标与最新长度并重新读取缓冲区。
- `parse_i64(str): option[i64]` 接受可选负号和 ASCII 十进制数字，格式错误或超出有符号 64 位范围返回 `none`。Windows PE 默认保留 8 MiB 栈。
- 解析器在出错分支的行尾或右花括号处恢复，容器恢复跟踪嵌套定界符。`tests/m5/` 覆盖诊断、GC 压力、深递归和双端构建。

## M5.2 · `for..in`、`str` 索引、字符串算法与 `panic`

- **上下文 `in`**：`for <name> in ...` 仅在 token 序列为 `ID ID("in")` 时进入遍历头，`for i in a..b` 生成 `ForRange`，`for x in coll` 生成 `ForIn`；其余仍是 `for cond` 条件循环，`in`、`in_word` 等标识符与旧语法零变化，全局关键字仍为 17 个。
- **语义**：区间两端须为整数（起点 `E0310`、终点 `E0304`），循环变量在子作用域内绑定为 `i64`；`ForIn` 接受 `list[T]` / `view[T]`（当次元素为 `T`）与 `str`（`u8`），其余类型 `E0310`。循环不保证返回，`ForRange` / `ForIn` 恒返回 `0`。
- **代码生成**：`continue` 一律跳到隐藏的 `step` 标签（先推进计数器再重判条件）。`ForRange` 只求值两端各一次，隐藏游标每轮拷入用户变量槽，故循环体内改写循环变量既不破坏计数，闭包捕获也拿到当次快照。`ForIn` 把集合指针与初始长度各存一次（体内 `push` 不会造成死循环），每轮从表头**重新读取** `data` 缓冲（扩容后仍正确），再按 `list` / `slice` / `str` 三种布局取元素。
- **`s[i]: u8`**：只读下标带运行期越界检查（`RUNTIME ERROR: str index out of bounds`，退出码 1）；`s[i] = ...` / `s[i] += ...` 编译期 `E0317`，不再级联 `E0304`。
- **字符串算法迁入标准库**：原有六个内置方法迁至 `std/strings` 普通函数（contains / starts_with / ends_with / find / trim / split），删除编译器专用 AST/IR 节点及汇编；保留字节语义，find 返回 option[i64]，trim 只去除 32/9/13/10，split 左到右非重叠、保留空字段、空分隔符按字节切分。不保留旧方法别名。Core 保留字符串索引、切片、长度和基本运算；字符串算法属于 Std。
- **`panic(msg: str): never`**：打印 `PANIC (<file>:<line>): <msg>` 后 `exit(1)`；`never` 为底类型，`none => panic(...)`、`if/else` 表达式、`ret` 位置与 `fun f(): i64 { panic(...) }` 均不再触发 `E0205`，但被 `&&` / `||` 短路或置于 `assert` 第二参数时仍不满足返回检查。`let f = panic` 为 `E0311`，参数错误为 `E0312`。
- `tests/m5_2/` 覆盖全部循环形态、闭包逐轮快照、体内 `push` 扩容、越界陷阱、六个字符串库函数与 GC 抖动、`panic` 各位置与全部负向诊断，并校验双端 PE32+ / 静态 ELF64。

## M5.3 · `dopant fmt` 确定性无损格式化

- **单一标准格式**：`dopant fmt [--check] [--stdout] <file.dp | dir>...` 把源码重排为唯一标准写法——4 空格缩进；二元/赋值运算符（含 `=>`）两侧各一个空格；一元 `-x` / `!flag` 后不加空格；区间 `0..n`、`xs[1..4]`、`xs[..]` 内无空格；逗号前无空格、后一个空格；`a: i64` 冒号后一个空格；`.` 与后缀 `?` 紧贴操作数；单行 `{ ... }` 内部各一个空格而 `{}` 保持空；行尾注释 `#` 前两个空格，独立注释行取当前块缩进。`pre` / `post` 相对 `fun` 行多缩进 1 级，收尾 `{` 回到 `fun` 行缩进。
- **无损且幂等**：`src/fmt.dp` 自带独立轻量扫描器（`lexer.dp` 零改动），字符串、字符字面量、`0x...` 数字与 `#` 注释一律保留原始字节切片，因此只重排空白、绝不改写任何 token 文本，`fmt(fmt(src)) == fmt(src)` 恒成立；把整份 `src/` 格式化后重新编译，产物与未格式化时字节完全相同。
- **换行与空行**：`\r\n` / `\r` 统一为 `\n`；行尾空白剥除；连续空行压缩为 1 行；首尾空行丢弃；输出结尾恰好一个 `\n`（空文件输出空串）。
- **安全闸门优先**：每个目标先过 `lex_with_diags` + `parse_program`，任一文件有词法/语法错误即打印诊断并退出 1，绝不改坏任何文件。`--check` 仅打印 `needs formatting: <path>` 并以 1 退出（全部合规时输出 `OK`）；`--stdout` 只打印单文件结果不落盘；默认就地写回（`write_file` 失败即报错退出 1）。目录递归只收 `.dp` 并按 `sort_strs` 排序，跳过 `.git`、`build`、以 `.` 开头的目录与名字以 `.dp` 结尾的目录。
- `tests/m5_3/` 覆盖脏缩进 / CRLF / 多空行 / 行尾空格、二元与一元 `-`、区间四态、`fun` 三种形态、契约、单语句 / 块 / map 字面量分支、`if` 表达式、注释与 UTF-8 转义字符串，并验证 `--check` / `--stdout` / 目录递归 / 语法错误不落地，以及 `tests/m5` 与 `tests/m5_2` 的 `features.dp` 格式化后仍双端编译、运行输出不变。

## M6.1 · 统一 `?`、短路 `??`、输出内建、`i64` 下界与 `for true`

- **`?`**：返回 `option[U]` 或 `result[U, E]` 的函数/闭包里，后缀 `?` 解开 `some`/`ok`，`none`/`err` 则跳进含 `post` 的函数收尾。两边种类不一致、操作数不是这两种包装，或 `result` 错误类型不兼容，均为 `E0406`；其它返回类型为 `E0405`。`option` 的 tag `0` 是 `none`、`1` 是 `some`，与 `result`（`0` = `ok`，`1` = `err`）相反。
- **`??`**：优先级低于 `||`、右结合。左操作数必须是 `option[T]` 或 `result[T, E]`（否则 `E0313`）。`some`/`ok` 直接产出 `T` 且不求值右侧；`none`/`err` 才求值右侧。右侧是值（上下文为 `T`，因此 `[]` / `{}` / `none` / `ok` / `err` / `0..255` 能定型）或单条 `ret` / `break` / `continue`。`a ?? b ?? c` 解析为 `a ?? (b ?? c)`，花括号映射字面量仍是表达式。类型不合为 `E0304`。表达式是否发散只看左侧。
- **输出**：`println` / `eprint` / `eprintln` 与 `print` 一样只接受一个 `str`。`print` 与 `eprint` 不追加换行；`println` / `eprintln` 再写一个 `\n`。`eprint` / `eprintln` 走 stderr（Windows `STD_ERROR_HANDLE`，Linux fd 2）。
- **`i64` 下界**：`-9223372036854775808` 与 `-0x8000000000000000` 折叠为最小值；裸的同一数量级在语义阶段报 `E0005`。无 `break` 的 `for true`（内层循环的 `break` 不算）视为必定离开，满足 `E0205`。
- `tests/m6_1/` 覆盖双端运行、短路、诊断与 `dopant fmt`。全局关键字仍是 17 个。`stage0/` 无改动。

## M6.2 · Linux `syscall` 逃生舱与系统原语明面化

- **双端系统逃生舱（不做臃肿跨平台大标准库）**：
  - **Windows**：沿用零头文件、零链接器的 `extern "xxx.dll" fun ...` 直写 PE IAT；
  - **Linux**：新增 `syscall(nr [, a1..a6]): i64` 内建（1~7 个参数，支持整数与 `.data` 裸指针，缺省参数补 0），Linux 静态 ELF64 下直出 `rax/rdi/rsi/rdx/r10/r8/r9; syscall`，Windows 下保留运行期 trap，使 `if host_os() == "linux" { syscall(...) }` 单份源码可双端构建。
- **公开已有双端 OS 原语**：将编译器自举早已依赖的 `os_pid`、`os_run`、`os_remove`、`os_is_dir`、`os_list_dir` 正式纳入 `AI_SPEC.md`、`showcase.html` 与 `tests/m6_2/` 回归套件。`stage0/` 零改动，全局关键字仍是 17 个。

## M7 · `f32` / `f64` 原生浮点数（已实现）

- **语法与定型**：`1.25`、`0.5`、`1e-3`、`2.0e+4` 是十进制浮点字面量；默认 `f64`，在 `f32` 目标、实参或显式 `f32(字面量)` 上下文中直接舍入为 `f32`，**不先经过 `f64`**。`0..n` 仍是区间，`2` 仍是整数；`let x: f32 = 2` 必须报类型错。小数语法要求点号后有数字，不支持 `1.` 或 `.5`；指数必须含数字。正数非零溢出报 `E0008`，非法小数后缀报 `E0009`，浮点字面量最长 2048 字节；极小有限数可以舍入为带符号零，支持次正规数。
- **确定性精度**：`src/decimal.dp` 以十进制大整数比较/减法完成到 IEEE 754 的最近值、平局取偶数舍入，不依赖 C 标准库、Python 运行时或宿主平台的十进制浮点解析。运行期标量 SSE2 算术、比较、取整按 IEEE 754，使用初始化为 `0x1f80` 的 MXCSR（最近/偶数舍入、异常掩蔽、保留次正规数）。`+0`/`-0` 相等，任何 NaN 的有序比较为假且 `NaN != NaN`。浮点除零生成 `inf`/`nan`，不会执行整数式除零 trap。
- **类型与转换**：支持 `+ - * /`、一元负号、`+=`/`-=`，以及六种比较运算；`%`、整数位运算与浮点布尔条件不允许。数字转换用 `f32(...)`、`f64(...)`、`i64(...)` 显式指定；`i64(float)` 向零截断，NaN、无限或超出有符号 64 位范围时打印 `RUNTIME ERROR: float outside i64 range` 并退出 1。u8/u16/u32/i32(float) 不支持。`f32_bits`/`f64_bits` 和 `f32_from_bits`/`f64_from_bits` 做原始位模式转换，`f32` 仅使用低 32 位。
- **文本 API**：`parse_f32` / `parse_f64` 返回 `option[T]`，接受可选 `+/-` 的十进制数字/指数，以及小写 `inf`/`nan`；无效输入或溢出返回 `none`。`format_f32` / `format_f64` 输出**精确十进制展开**（例如 `format_f32(f32(0.1)) == "0.100000001490116119384765625"`），**不是最短表示，也不是固定位数或科学计数法**；整数格式含 `.0`，保留负零，特殊值小写。这些文本函数通过 `runtime/float_text.dp` 按需链接，其底层复用编译器的十进制转换算法。
- **数据布局/ABI**：为兼容现有自举调用模型，Dopant **内部函数**用 GPR/栈槽传递浮点位模式，浮点计算短暂使用 XMM0/XMM1，结果返回相应 GPR；普通结构体字段按自然对齐（`f32` 占 4 字节）；列表元素、闭包捕获及调用槽位仍使用原来的布局（`f32` **不是**紧密 4 字节数组）。Windows x64 与 Linux 静态 ELF64 都生成可执行机器码；但尚未实现**对外** Windows DLL/系统 C ABI 的浮点 XMM 参数/返回值，任何浮点 `extern` 声明显式拒绝（`E0107`/`E0106`）；Linux 原生 `syscall` 仍仅接受整数/裸指针参数。未提供向量类型、SIMD 自动向量化或 `f32` 数组紧凑布局。
- **验证**：`tests/floats/` 覆盖两个格式的 156 个独立精确舍入向量、150 组随机及边界位模式的 format/parse 往返、NaN 无序条件跳转、结构体/枚举/容器/闭包/多参数、负零/次正规数、28 项诊断、五种非法浮点转整数的运行时陷阱、`dopant fmt` 幂等与 `dopant test`。执行 `python test.py` 验证 stage0 + 全部历史回归 + gen1/gen2 字节不动点；Windows 实际运行、两种目标文件格式验证。2026-12-02 的补充验收还在 QEMU x86-64 Linux 内核上实际运行了功能套件（`native floats OK`）、独立舍入验证程序（`oracle OK`）和 150 组位模式往返程序（`roundtrip OK`），均以成功状态结束；该虚拟机测试并非日常 `python test.py` 的一部分。

## Linux 最小虚拟机执行测试（M7 验收工具）

- `tests/linux_vm/init.dp` 是纯 Dopant 编写的极简 `/init`，以 PID 1 身份运行，用 `os_run("/test")` 启动真正的被测 Linux ELF 并报告子进程退出码，然后调用 `SYS_reboot(LINUX_REBOOT_CMD_POWER_OFF)` 正常关机。此举替代了旧临时脚本 `build/fp_vm.py` 中“PID 1 退出导致 Kernel panic，再将 `exitcode=0` 误当成功”的做法。
- `tests/linux_vm/run.py` 使用 Python 标准库生成 CPIO+gzip 内存根文件系统，QEMU 启动真实 Linux x86-64 内核（可复用 Windows WSL kernel）。同时检查**子程序退出码**、QEMU 退出码、正常关机消息和无 panic，并用随机握手令牌避免把测试程序的任意 stdout 错认成结果。额外启动退出码 7 的失败对照组；宿主端 `test_runner.py` 验证 8 种结果协议情况。
- **按需运行** `python test.py --linux-vm`；普通 `python test.py` 仍无需 QEMU 或 Linux 内核。测试不依赖发行版、libc、Shell、磁盘镜像；完整串口日志保存在 `build/linux-vm-*.log`。实现与参数说明见 `tests/linux_vm/README.md`。

## M9.3 · `for k, v in map`（零快照键值遍历）

- **语法**：`for k, v in m { ... }`，`m: map[K, V]`；`k`、`v` 分别静态推导为 `K`、`V`，只在此作用域存在，必须不同名（`E0307`）。单变量 `for x in map` 仍拒绝（`E0310`）。不引入元组与新关键字。
- **实现**：以 O(1) 栈槽保存 `cap`、`states`、`keys`、`vals` 引用和索引，扫描固定容量范围的开放寻址哈希表槽，访问时检查 `state == 1`，无 `map.keys()` 临时列表、无 key/value 全量拷贝、无版本计数器或锁；时间 O(capacity)，额外空间 O(1)。局部 `v` 的重新绑定不修改 map，引用结构体对象本身可继续被修改。
- **修改规则**：与 Go 不同，不承诺遍历期间修改 map 的元素访问顺序、恰好一次或增删可见性；**只承诺内存安全和有限遍历**。迭代器把旧数组指针保存在 GC 可扫描的栈槽，即使循环体触发哈希表扩容、重建、垃圾回收，也不会访问已被回收的内存。普通不修改的遍历仍保证遍历开始时全部元素各一次、顺序不定。
- **验证**：`tests/map_pairs/` 覆盖空 map、复杂值类型、`u8`、浮点值、嵌套、`break` / `continue`、表达式只求值一次、扩容 + GC、双端原生生成、诊断及 `dopant fmt` 幂等；Linux QEMU 执行也纳入集成用例。

## M10 · 失败路径可靠性（运行时定位 + 编译期复杂度保护）

- **运行时可行动诊断**：整数 `/`、`%` 对 0 的除数、`i64::MIN / -1` 和 `i64::MIN % -1` 明确报告原因并 `exit(1)`，避免依赖 OS 产生不可解释的 CPU `#DE` 异常；`list` / `slice` / `str` 下标、列表和切片区间越界、`i64(float)` 非法转换均报告 `RUNTIME ERROR: ... at file:line:col`。浮点 `/ 0.0` 仍采用 IEEE 754 `inf` / `nan`。
- **故障数据没有扩张 ABI**：调用 `emit_fail_at` 时源码位置被编译器构建为常量字符串，沿用现有 `_rt_print` / `_rt_exit`。新增报错字符串和字面量在 `collect_program_strings` 阶段登记。**没有**引入通用 PC→行表、栈回溯、信号处理或 OS 线程错误恢复；任意机器错误仍可能直接终止进程。
- **失败输入保护**：在 `parse_file_diags` 的 lexer 结果进入递归 parser 和 sema 之前，迭代扫描每行 token 数（上限 4096）及括号/中括号/花括号嵌套深度（上限 256），超限报 `E0120`，避免前端深递归导致宿主机崩溃。未闭合分隔符额外报告 `E0121` 到**开括号位置**，并继续正常解析以保留其他错误。此上限是当前实现的资源防护，不是语言语义公理；对其它病态生成输入暂不承诺绝对不崩溃。
- **回归**：`tests/m10/run.py` 覆盖 11 类运行时故障、正常算术/索引、Windows PE 与 Linux ELF、4000 层括号、50,000 项加法链、漏括号及后续错误恢复。`tests/linux_vm/run.py` 额外执行安全路径 Dopant ELF，并已通过 QEMU 单独实测除零、整数溢出和越界（退出 1，打印源码位置，关机正常）；历史浮点和语法负例测试适配新增的明确错误信息。是否实际减少 AI 修复轮次，需后续用相同任务和不同诊断版本做受控 A/B，**目前不宣称有此效果**。

## M11 · 单一开放 `!T` 错误模型（当前决议，可继续演进）

**此节覆盖前文 M2/M6/M9.2 关于 `result[T,E]` 作为首选 API、`!T` 为闭合推断错误集合的历史设计；历史里程碑原文仅用于追溯，不代表当前规范。**

- **公开契约稳定**：`!T` 表示可能成功产出 `T`、也可能携带失败。2026-12-06 修订：`!T` 仅用于函数（含闭包、方法及函数类型）的返回契约，不是一等数据类型；禁止局部、参数、字段、容器元素及嵌套 `!!T`。内部仍降低为 `result[T,error]`，不允许源码用此别名绕过限制。调用产生的结果必须在当前位置用 `?`、`??`、`match` 或同契约 `ret` 消费；禁止暂存、传参、裸调用和静默丢弃。函数内部调用新增错误来源，不再改写外部签名；删除全程序 `effects.dp` 不动点推断及闭合集合穷尽要求。
- **唯一推荐路径**：`ret value`（成功），`err error_value`（失败，仅为 `!T` 函数的控制流语句，允许在 `??`、`match` 分支里提前退出），`?`（传播），`match { ok(v) => ...; err(e) => ... }`（边界处理）；`!void` 用裸 `ret` 成功。`?` 从旧 `result[T,E]` 到开放 `!T` 的转换只装箱一次；开放 `error` 在后续 `?` 中原样传递。`option[T]` 只表示值缺席，不自动把 `none` 变成错误。
- **可追溯错误**：`error` 本身是一等类型，可以保存于变量、结构字段和容器、传参、返回或通过 `err e` 原样传播。`error` 描述符包含名义类型字符串、原始值与消息，另存可选的格式化方法入口，目标机上当前使用 32 字节堆对象；`!T` 使用 RAX/RDX 双寄存器返回，无外层堆对象。`e.is(Type)` 判断类型，`e.as(Type)` 返回 `option[Type]` 并原样恢复负载，`str(e)` 在调用时执行原始类型定义的无参 `str(): str` 方法；否则返回默认 `Type.Variant`、类型名或字符串错误的原文字。装箱与传播不执行格式化；方法入口由编译器解析并保留；暂不包含隐式 cause chain 或完整动态接口。类型身份当前依赖全程序内规范类型名比对，**不保证分离编译 ABI**。
- **单一错误系统（2026-12-09）**：删除源码 `result[T,E]`、`ok(x)` 与 `err(x)` 值构造器；`ok(v)` / `err(e)` 仅是 match 模式。`error(x)` 显式擦除非 void 值，已有 error 原样返回；与 `err x` 共享装箱逻辑。需要保存完整业务结果时使用领域 enum / struct。保留枚举穷尽检查，不再要求跨模块穷尽错误。
- **验证**：`tests/open_error/` 覆盖非法嵌套 `!T`、未消费调用、一等 `error`、动态错误投影、保留带负载原始枚举、字符串错误、跨层传播、显式 error 转换及旧语法拒绝；`tests/m9_2/` 验证底层函数实现变更不会破坏调用者、私有错误不会泄露公开类型、跨包标准库与 TCP。`python test.py --linux-vm` 验证 Python 冷启动、gen1/gen2 字节不动点、所有历史测试及 QEMU Linux 客体。

### 统一字符串转换协议（2026-12-09）

- `str(x)` 是唯一推荐的显式字符串转换入口：内建整数、浮点数、布尔、字符串和字节视图复用现有转换；用户 struct/enum 可声明无参 `fun (x: T) str(): str`，具体类型已知时静态分发并遵守普通可见性规则。
- `f"{x}"` 复用同一转换规则；不引入任意运算符重载、通用 interface 或反射。没有转换规则的普通类型直接编译报错。
- 擦除类型的 `error` 复用已有单 formatter 指针，装箱与传播不执行格式化，错误对象布局不变；`itoa` 与错误专属 `message` 已移除；浮点专用格式化函数暂保留。动态分发以明确的内建函数协议为边界，目前仅 `str`，不预设通用动态接口。动态格式化可以调用原错误类型的非公开 formatter（与旧错误协议相同）。

## 8. 已确认的工程决策（Resolved Decisions）

1. **函数返回值风格**：全函数统一要求显式 `ret`（Go 风格，零歧义）；表达式型 `match` 分支产出值。
2. **错误与可选语法（M11 覆盖旧决定）**：新 API 以仅限返回契约的 `!T` 为唯一推荐失败形式，开放 `error` 保留具体类型和值，`?` 负责传播；`option[T]` 仍独立，`result[T,E]` 已移除。
3. **执行方式**：单主线演进，由当前 Agent 直接起仓推进 M0 → M1 并通过本地编译、测试与 `gen2 == gen3` 字节级不动点验证。

### Bulk list extension

`extend(dst, src)` appends a shallow snapshot of a same-element-type list or view; byte lists also accept str. Both arguments are evaluated once in order, then the source range is checked. The implementation reserves once, keeps the source owner rooted, reloads its data after reserve, copies words and a byte tail, then publishes the new length. Self-extension and owner-following subranges are valid; no implicit element casts. An invalidated view traps before any append. Raw pointer mutation remains unsafe.


### Safe byte conversion and list removal

`str(v: view[u8]): str` validates the complete live view range and copies its
bytes into an independent immutable string. Like existing byte slices, the
result preserves arbitrary bytes, including NUL; it is not UTF-8 validation.
The original unsafe `str_new(ptr, len)` remains for native interop and the
frozen compiler's dependencies.

`pop(xs: list[T]): option[T]` removes the last element, returns none on an
empty list, and clears the removed slot. `truncate(xs: list[T], n: i64): void`
only shrinks, traps unless 0 <= n <= xs.len, and clears discarded slots.
Both preserve capacity and owner-following views check the live length.
Legacy direct list length assignments (including compound assignments)
check 0 <= new length <= capacity, but retain backing contents for scratch
buffer reuse; direct growth may expose stale or uninitialized slots and is
not a safe substitute for push/extend. Use pop/truncate for ordinary removal.

String ordering (`< <= > >=`) is unsigned byte lexicographic, including embedded NUL; a proper prefix is smaller. No locale, Unicode normalization or implicit type conversion. Equality retains exact byte equality.

Map read/write uses only `m[k]: option[V]` and `m[k] = v`. Builtin map get/set aliases are removed; has/del/keys remain. User-defined methods are unaffected.

2026-12-07: `defer` is now reserved; cleanup may discard ordinary return values, but not unhandled fallible returns. Existing outer-body, single-expression, and early-exit restrictions are unchanged. The active keyword count is 19, including the previously omitted `asm`.

2026-12-07: reserve `err` (20 active keywords). Failure statement `err value` and match patterns remain; user identifiers named err must be renamed. 2026-12-09: remove the legacy constructor.


### Package-scope let

Package let is an immutable compile-time value, not a runtime variable. Scalar and str literals, other package constants, layout queries, integer/boolean/string operators, and floating literals with unary sign are supported. Evaluation is independent of declaration order and checks cycles, type compatibility, division and shift errors. Integer arithmetic follows existing i64 wrap and signed division semantics. Local bindings shadow package bindings; imported constants require pub. No global var, aggregate initializers, runtime calls, float arithmetic or runtime initialization. The semantic pass substitutes typed literals; codegen and GC need no changes.

The Python cold-bootstrap translator still accepts its existing restricted compiler-source subset; do not use top-level let inside src/ until that seed also supports it. dopant doc includes inferred or annotated types for public constants.
