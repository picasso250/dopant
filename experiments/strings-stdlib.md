# String algorithms: Core → Std

Base: 7d184a6. Candidate: ordinary Dopant functions in std/strings, no builtin aliases or compiler special cases. Windows x64 local microbenchmark, 2026-12-09.

Each workload uses the same inputs and expected output. Build with the respective native compiler and std root; run five alternating baseline/candidate samples, subprocess startup included. These small samples are indicative, not a general performance claim.

| Workload | Baseline median ms | Candidate median ms | Baseline bytes | Candidate bytes | Output |
| --- | ---: | ---: | ---: | ---: | --- |
| search | 15.016 | 33.224 | 15872 | 17408 | 6553600 |
| split_trim | 17.947 | 21.002 | 14848 | 16384 | 220000 |
| empty | 4.526 | 5.156 | 14336 | 13312 | ok |

Compiler size: 1,055,232 → 1,041,408 bytes. The long search is slower (~2.2x wall time); repeated trim/split is ~17% slower. The empty executable is 1 KiB smaller. Output equality holds for all workloads. The performance tradeoff is intentionally exposed; no optimization or AI productivity claim is made.

## Exact benchmark inputs

### search / old

```dopant
fun main() {
    let text = str(view(list_fill(65536, u8(97)))) + "END"
    let n = 0
    for i in 0..100 {
        n += text.find("END") ?? panic("find")
        assert(text.starts_with("aaaa") && text.ends_with("END"))
        assert(!text.contains("missing"))
    }
    println(str(n))
}
```

### search / new

```dopant
import "std/strings"
fun main() {
    let text = str(view(list_fill(65536, u8(97)))) + "END"
    let n = 0
    for i in 0..100 {
        n += strings.find(text, "END") ?? panic("find")
        assert(strings.starts_with(text, "aaaa") && strings.ends_with(text, "END"))
        assert(!strings.contains(text, "missing"))
    }
    println(str(n))
}
```

### split_trim / old

```dopant
fun main() {
    let text = " a,b,c,d,e,f,g,h,i,j, "
    let n = 0
    for i in 0..20000 {
        let parts = text.trim().split(",")
        n += parts.len
    }
    println(str(n))
}
```

### split_trim / new

```dopant
import "std/strings"
fun main() {
    let text = " a,b,c,d,e,f,g,h,i,j, "
    let n = 0
    for i in 0..20000 {
        let parts = strings.split(strings.trim(text), ",")
        n += parts.len
    }
    println(str(n))
}
```

### empty / old

```dopant
fun main() { println("ok") }
```

### empty / new

```dopant
fun main() { println("ok") }
```

## Raw samples

```json
{
  "search": {
    "old": {
      "median_ms": 15.016,
      "samples_ms": [
        32.745,
        15.022,
        13.7,
        15.016,
        14.106
      ],
      "exe_bytes": 15872,
      "stdout": "6553600"
    },
    "new": {
      "median_ms": 33.224,
      "samples_ms": [
        52.016,
        33.305,
        32.965,
        33.224,
        32.347
      ],
      "exe_bytes": 17408,
      "stdout": "6553600"
    }
  },
  "split_trim": {
    "old": {
      "median_ms": 17.947,
      "samples_ms": [
        39.345,
        17.269,
        17.559,
        17.947,
        18.793
      ],
      "exe_bytes": 14848,
      "stdout": "220000"
    },
    "new": {
      "median_ms": 21.002,
      "samples_ms": [
        38.094,
        20.282,
        21.002,
        20.246,
        21.007
      ],
      "exe_bytes": 16384,
      "stdout": "220000"
    }
  },
  "empty": {
    "old": {
      "median_ms": 4.526,
      "samples_ms": [
        22.166,
        4.844,
        3.977,
        4.526,
        4.305
      ],
      "exe_bytes": 14336,
      "stdout": "ok"
    },
    "new": {
      "median_ms": 5.156,
      "samples_ms": [
        22.083,
        5.328,
        4.748,
        5.156,
        4.273
      ],
      "exe_bytes": 13312,
      "stdout": "ok"
    }
  }
}
```
