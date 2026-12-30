"""Experimental source-only seed: translate the compiler subset of Dopant to Python.

Not a general Dopant implementation. Native compiler codegen/assembler/linker run
unchanged in Python; all compiler dependencies are compiled by that code.
"""
import ast
from enum import Enum
import keyword
import os
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
TOKEN = re.compile(r'(?P<skip>[ \t\r]+|\#[^\n]*)|(?P<string>f?"(?:\\.|[^"\\])*")|(?P<char>\'(?:\\.|[^\'\\])\')|(?P<num>0[xX][0-9a-fA-F]+|[0-9]+)|(?P<id>[A-Za-z_][A-Za-z_0-9]*)|(?P<op>\?\?|\.\.|<<=|>>=|=>|==|!=|<=|>=|&&|\|\||<<|>>|[+*/%&|^\-]=|[{}()\[\].,:!?~+*/%&|^<>=\-\n])')
MASK = (1 << 64) - 1

def i64(n):
    n = int(n) & MASK
    return n if n < 1 << 63 else n - (1 << 64)

def u8(n): return n & 255

def div(a,b):
    # Truncation toward zero.  Python floor-division already truncates toward
    # zero when signs match; for mixed signs negate the numerator first.
    return (a//b) if (a<0)==(b<0) else -((-a)//b)

def mod(a,b): return a - div(a,b)*b

def q_setlen(a,n):
    if n>len(a): a.extend([0]*(n-len(a)))
    else: del a[n:]

class S(bytes):
    @property
    def data(self): return self
    def __add__(self, other):
        if type(other) is int: return Pointer(self,other)
        return S(bytes.__add__(self,other))

class Pointer:
    __slots__ = ("owner","at")
    def __init__(self, owner, at=0): self.owner,self.at=owner,at
    def __add__(self,n): return Pointer(self.owner,self.at+n)
    def __getitem__(self,n): return self.owner[self.at+n]
    def __setitem__(self,n,v): self.owner[self.at+n]=v

class L(list):
    @property
    def data(self): return self
    def __add__(self,n):
        if type(n) is int: return Pointer(self,n)
        return L(list.__add__(self,n))

class M(dict):
    def __getitem__(self,k): return self.get(k)
    def has(self,k): return k in self
    def q_del(self,k): return self.pop(k,None) is not None
    def keys(self): return L(super().keys())

def qclass(name, fields):
    # Named parameters keep keyword construction and its arity check in C.
    ns={}
    exec("def __init__(self,"+",".join(fields)+"):\n"+
         "".join(f" self.{f}={f}\n" for f in fields),ns)
    return type(name,(),{"__slots__":fields,"__init__":ns["__init__"]})

def __str_new(p,n):
    if type(p) is Pointer:
        return S(p.owner[p.at:p.at+n])
    return S(p[:n])

def ptr_slice(a,off,n):
    # Fast path for the common `__str_new(s + off, n)` idiom: avoid building a
    # Pointer and going through S.__add__ + __str_new when `off` is an integer.
    if type(off) is int and (type(a) is S or type(a) is L):
        return S(a[off:off+n])
    return __str_new(a+off,n)

def _pure_size(node):
    # These generated expressions only read values. Avoid moving an addition
    # across a length expression that calls an arbitrary function.
    if isinstance(node, (ast.Name, ast.Constant)): return True
    if isinstance(node, ast.Attribute): return _pure_size(node.value)
    if isinstance(node, ast.BinOp):
        return isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)) and _pure_size(node.left) and _pure_size(node.right)
    if isinstance(node, ast.Call):
        return isinstance(node.func, ast.Name) and node.func.id=="len" and len(node.args)==1 and not node.keywords and _pure_size(node.args[0])
    return False

def _split_plus(s, size):
    node=ast.parse(s, mode="eval").body
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and _pure_size(ast.parse(size, mode="eval").body):
        return ast.unparse(node.left),ast.unparse(node.right)
    return None

def qstr(x):
    if type(x) is bool: return S(b"true" if x else b"false")
    if isinstance(x,int): return S(str(i64(x)).encode())
    return x if type(x) is S else S(x)
def qprint(s): sys.stdout.buffer.write(bytes(s));sys.stdout.buffer.flush()
def __fs_read_file(path):
    try:return L(Path(os.fsdecode(path)).read_bytes())
    except OSError:return L()
def __fs_write_file(path, data):
    try:
        raw=bytes(data); target=Path(os.fsdecode(path))
        n=target.write_bytes(raw)
        if os.name!="nt" and raw.startswith(b"\x7fELF"): target.chmod(0o755)
        return n
    except OSError:return -1
def __fs_list_dir(path):
    try:return L(S(n.encode("utf8")) for n in os.listdir(os.fsdecode(path)) if n not in (".",".."))
    except OSError:return L()
def __fs_remove(path):
    try:Path(os.fsdecode(path)).unlink();return 0
    except OSError:return -1
def parse_i64(s):
    try:
        n=int(s)
        return n if -(1<<63)<=n<1<<63 else None
    except ValueError:return None
def panic(s): raise RuntimeError(s)
def embed_file(path):return L(Path(path).read_bytes())
def qname(x):return "q_"+x if keyword.iskeyword(x) else x
def unsupported(*a):raise RuntimeError("operation outside bootstrap subset")
class UnavailableModule:
    def __getattr__(self,name):
        raise RuntimeError(f"bootstrap cannot execute imported module member {name}")

def qassert(x,*a):
    if not x:raise AssertionError(a)

def lex(s):
    pos=0; line=1;out=[]
    # finditer keeps the scan in C; the explicit gap check preserves the
    # original "unexpected character" diagnostic.
    for m in TOKEN.finditer(s):
        if m.start()!=pos:raise SyntaxError(f"line {line}: {s[pos:pos+60]!r}")
        t=m.group();kind=m.lastgroup
        if kind!="skip":out.append((t,line,kind))
        line+=t.count("\n");pos=m.end()
    if pos!=len(s):raise SyntaxError(f"line {line}: {s[pos:pos+60]!r}")
    out.append(("<EOF>",line,"eof"));return out

# Dopant precedence, weak to strong (comparison below shifts).
PRE={op:i for i,ops in enumerate([["??"],["||"],["&&"],["|"],["^"],["&"],["==","!="],["<",">","<=",">="],["<<",">>"],["+","-"],["*","/","%"]],1) for op in ops}

def is_seq_type(tt):
    # Only recognize complete, simple sequence types. In particular a function
    # returning an array and a scalar/option are not themselves sequences.
    return tt==["str"] or (len(tt)==3 and tt[1:]==["[","]"])

def is_seq_value(value):
    # Inspect the entire emitted expression, never its textual prefix.
    # These constructors/helpers always produce S or L in the seed.
    node=ast.parse(value, mode="eval").body
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in (
        "S", "L", "str", "bytes", "list_fill", "__str_new", "ptr_slice", "__fs_read_file")

class Translate:
    def __init__(self,path,source=None):
        self.path=Path(path);self.t=lex(self.path.read_text(encoding="utf8") if source is None else source)
        self.p=0;self.code=[];self.indent=0;self.scope=[{}];self.seq=set();self.uid=0
    def peek(self,n=0):return self.t[self.p+n][0]
    def take(self):t=self.peek();self.p+=1;return t
    def accept(self,s):
        if self.peek()==s:self.p+=1;return True
        return False
    def need(self,s):
        if not self.accept(s):self.fail(f"expected {s!r}")
    def fail(self,msg):
        raise SyntaxError(f"{self.path}:{self.t[self.p][1]}: {msg}; next={self.t[self.p:self.p+8]}")
    def nl(self):
        while self.accept("\n"):pass
    def emit(self,s):self.code.append("    "*self.indent+s)
    def fresh(self):
        self.uid+=1;return f"_v{self.uid}"
    def bind(self,name):
        v=self.fresh();self.scope[-1][name]=v;return v
    def resolve(self,name):
        for scope in reversed(self.scope):
            if name in scope:return scope[name]
        return {"true":"True","false":"False","none":"None"}.get(name,qname(name))
    def is_seq(self,name):
        return self.resolve(name) in self.seq
    def mark_seq(self,name):
        self.seq.add(self.resolve(name))
    def skip_type(self,stops):
        depth=0;out=[]
        while self.peek()!="<EOF>":
            x=self.peek()
            if depth==0 and x in stops:return out
            out.append(x)
            if x in ("[","("):depth+=1
            elif x in ("]",")"):depth-=1
            self.take()
        self.fail("unfinished type")
    def skip_block(self):
        self.need("{");depth=1
        while depth:
            x=self.take()
            if x=="{":depth+=1
            if x=="}":depth-=1
            if x=="<EOF>":self.fail("unfinished block")
    def items(self,end):
        out=[];self.nl()
        while self.peek()!=end:
            out.append(self.expr());self.nl()
            if not self.accept(","):break
            self.nl()
        self.need(end);return out
    def expr(self,minp=0,struct=True):
        token,line,kind=self.t[self.p];self.p+=1
        seq_id=False
        if token in ("!","-","~"):
            a=self.expr(12,struct)
            left={"!":f"(not {a})","-":f"(-{a})","~":f"(~{a})"}[token]
        elif token=="(":
            left="("+self.expr()+")";self.need(")")
        elif token=="[":
            self.fail("bare '[...]' list literals were removed; write list[T]{ ... } or view[T]{ ... }, for example list[i64]{ 1, 2 } or view[i64]{ 1, 2 }")
        elif token=="{":
            self.fail("bare '{...}' map literals were removed; write map[K, V]{ ... }, for example map[str, i64]{ \"a\": 1 }")
        elif kind=="string":
            if token.startswith('f"'):
                # The bootstrap subset uses simple variable/field holes.
                val=ast.literal_eval(token[1:]);parts=[]
                for i,x in enumerate(re.split(r'\{([^{}]+)\}',val)):
                    if i%2:
                        sub=Translate(self.path,x);sub.scope=self.scope
                        parts.append("qstr("+sub.expr()+")")
                    else:parts.append("S("+repr(x.encode())+")")
                left="("+"+".join(parts)+")"
            else:left="S("+repr(ast.literal_eval(token).encode("utf8"))+")"
        elif kind=="char":left=str(ord(ast.literal_eval(token)))
        elif kind=="num":left=str(i64(int(token,16 if token.lower().startswith("0x") else 10)))
        elif kind=="id":
            left=self.resolve(token);seq_id=self.is_seq(token)
            if self.peek()=="[" and token in ("list","map","view"):
                self.take();depth=1
                while depth:
                    x=self.take()
                    if x=="[":depth+=1
                    elif x=="]":depth-=1
                    elif x=="<EOF>":self.fail("unfinished container type")
                if self.peek()=="{":
                    self.take();self.nl()
                    if token=="map":
                        pairs=[]
                        while self.peek()!="}":
                            k=self.expr();self.need(":");v=self.expr();pairs.append(f"{k}:{v}");self.nl()
                            if not self.accept(","):break
                            self.nl()
                        self.need("}");left="M({"+",".join(pairs)+"})"
                    else:
                        left="L(["+",".join(self.items("}"))+"])"
                    seq_id=token!="map"
            elif self.peek()=="[" and struct:
                saved=self.p;self.take();depth=1;ok=True
                while depth:
                    x=self.take()
                    if x=="[":depth+=1
                    elif x=="]":depth-=1
                    elif x=="<EOF>":ok=False;break
                if ok and self.peek()=="{":
                    self.take();fields=[];self.nl()
                    while self.peek()!="}":
                        k=qname(self.take());self.need(":");v=self.expr();fields.append(f"{k}={v}");self.nl()
                        if not self.accept(","):break
                        self.nl()
                    self.need("}");left=left+"("+",".join(fields)+")";seq_id=False
                else:
                    self.p=saved
            if struct and self.peek()=="{" and token not in ("true","false","none"):
                self.take();fields=[];self.nl()
                while self.peek()!="}":
                    k=qname(self.take());self.need(":");v=self.expr();fields.append(f"{k}={v}");self.nl()
                    if not self.accept(","):break
                    self.nl()
                self.need("}");left=left+"("+",".join(fields)+")";seq_id=False
        else:self.fail(f"unexpected expression {token!r}")
        while True:
            op=self.peek()
            if op==".":
                self.take();f=qname(self.take())
                # For a proven string/list, `.data` is the sequence itself.
                # No struct field is named len, so reads use the builtin.
                if not (f=="data" and seq_id):
                    left=f"len({left})" if f=="len" else f"{left}.{f}"
                seq_id=False
            elif op=="(":
                seq_id=False
                self.take();args=self.items(")")
                if left=="embed":
                    if len(args)!=1 or not args[0].startswith("S("):self.fail("embed path")
                    path=ast.literal_eval(args[0][2:-1]).decode()
                    left=f"embed_file({str((self.path.parent/path).resolve())!r})"
                elif left=="push" and len(args)==2:
                    # list.append has identical semantics; skip the wrapper call.
                    left=f"{args[0]}.append({args[1]})"
                elif left=="extend" and len(args)==2:
                    # list.extend already snapshots self-extension, matching the
                    # bootstrap helper's `list(b) if a is b else b` behaviour.
                    left=f"{args[0]}.extend({args[1]})"
                elif left=="u8" and len(args)==1:
                    left=f"({args[0]}&255)"
                elif left=="__str_new" and len(args)==2:
                    parts=_split_plus(args[0],args[1])
                    if parts:left=f"ptr_slice({parts[0]},{parts[1]},{args[1]})"
                    else:left=f"__str_new({args[0]},{args[1]})"
                else:left=f"{left}("+",".join(args)+")"
            elif op=="[":
                seq_id=False
                self.take();start="" if self.peek()==".." else self.expr()
                if self.accept(".."):
                    end="" if self.peek()=="]" else self.expr()
                    left=f"{left}[{start}:{end}]"
                else:left=f"{left}[{start}]"
                self.need("]")
            elif op in PRE and PRE[op]>=minp:
                seq_id=False
                self.take();self.nl();right=self.expr(PRE[op]+(op!="??"),struct)
                if op=="??":
                    tmp=self.fresh();left=f"({tmp} if ({tmp}:={left}) is not None else {right})"
                elif op=="+":left=f"({left}+{right})"
                elif op=="/":left=f"div({left},{right})"
                elif op=="%":left=f"mod({left},{right})"
                # Python ints are unbounded; the Gen 1 == Gen 2 byte check
                # fails loudly if any value needs 64-bit wraparound.
                elif op in ("*","-","<<","^","|","&"):left=f"({left}{op}{right})"
                else:left=f"({left} { {'&&':'and','||':'or'}.get(op,op)} {right})"
            else:break
        return left
    def block(self,scope=None):
        self.need("{");self.indent+=1;self.scope.append(scope or {});self.nl()
        old=len(self.code)
        while self.peek()!="}":
            self.stmt();self.nl()
        if len(self.code)==old:self.emit("pass")
        self.take();self.scope.pop();self.indent-=1
    def stmt(self):
        t=self.peek()
        if t=="let":
            self.take();name=self.take()
            seq=False
            if self.accept(":"):seq=is_seq_type(self.skip_type({"=","\n","}"}))
            self.need("=")
            if self.peek()=="match":
                var=self.fresh()
                self.match_stmt(var)
                self.scope[-1][name]=var
            else:
                val=self.expr()
                seq=seq or is_seq_value(val)
                target=self.bind(name)
                if seq:self.mark_seq(name)
                self.emit(f"{target} = {val}")
        elif t=="ret":
            self.take();self.emit("return"+("" if self.peek() in ("\n","}") else " "+self.expr()))
        elif t in ("break","continue"):self.emit(self.take())
        elif t=="if":
            self.take();self.emit("if "+self.expr(struct=False)+":");self.block()
            self.nl()
            while self.accept("else"):
                if self.accept("if"):
                    self.emit("elif "+self.expr(struct=False)+":");self.block();self.nl()
                else:self.emit("else:");self.block();break
        elif t=="for":
            self.take()
            if self.peek(1)=="in":
                name=self.take();self.need("in");value=self.expr(struct=False)
                if self.accept(".."):value=f"range({value},{self.expr(struct=False)})"
                var=self.fresh();self.emit(f"for {var} in {value}:");self.block({name:var})
            else:self.emit("while "+self.expr(struct=False)+":");self.block()
        elif t=="match":
            self.match_stmt()
        else:
            left=self.expr();end=self.p
            if self.peek() in ("=","+=","-=","*=","/=","%=","&=","|=","^=","<<=",">>="):
                op=self.take();right=self.expr()
                if op=="=" and self.t[end-1][0]=="len" and self.t[end-2][0]==".":
                    self.emit(f"q_setlen({left[4:-1]},{right})")
                else:self.emit(f"{left} {op} {right}")
            else:self.emit(left)
    def match_stmt(self,target=None):
        self.need("match")
        value=self.expr(struct=False);tmp=self.fresh()
        self.emit(f"{tmp} = {value}")
        self.need("{");self.nl();first=True
        while self.peek()!="}":
            pat=self.take();scope={};payload=None
            if pat in ("some","ok","err"):
                self.need("(");name=self.take();self.need(")")
                var=self.fresh();scope[name]=var
                if pat=="some":
                    condition=f"{tmp} is not None";payload=tmp
                else:
                    condition=f"{tmp}.tag == {pat!r}";payload=f"{tmp}.value"
            elif pat=="_":condition="True"
            elif pat=="none":condition=f"{tmp} is None"
            elif self.accept("."):
                variant=self.take()
                condition=f"{tmp} == {self.resolve(pat)}.{qname(variant)}"
                while self.accept("|"):
                    other=self.take();self.need(".");variant=self.take()
                    condition+=f" or {tmp} == {self.resolve(other)}.{qname(variant)}"
            else:self.fail("unsupported match pattern")
            self.need("=>")
            self.emit(("if " if first else "elif ")+condition+":");first=False
            self.indent+=1
            if payload is not None:self.emit(f"{var} = {payload}")
            self.scope.append(scope)
            if self.peek()=="{":
                self.indent-=1;self.block(scope);self.indent+=1
            elif self.peek()=="match":self.match_stmt(target)
            else:
                val=self.expr()
                self.emit(val if target is None else f"{target} = {val}")
            self.scope.pop();self.indent-=1
            self.nl();self.accept(",");self.nl()
        self.need("}")
    def translate(self):
        self.nl()
        while self.peek()!="<EOF>":
            t=self.take()
            if t=="import":
                path=ast.literal_eval(self.take())
                if path not in ("../std/encoding/json","../lib/dopant_fetch","../std/process"):
                    self.fail(f"bootstrap import not supported: {path}")
            elif t=="type":
                name=self.take();self.need("{");self.nl();fields=[]
                while self.peek()!="}":
                    fields.append(qname(self.take()));self.need(":")
                    self.skip_type({"\n",",","}"});self.accept(",");self.nl()
                self.need("}");self.emit(f"{name} = qclass({name!r},{fields!r})")
            elif t=="enum":
                name=self.take();self.need("{");self.nl();variants=[]
                while self.peek()!="}":
                    if self.t[self.p][2]!="id":self.fail("expected unit enum variant")
                    variants.append(qname(self.take()))
                    if self.peek() not in ("\n","}"):self.fail("bootstrap supports unit enum variants only")
                    self.nl()
                self.need("}");self.emit(f"{name} = Enum({name!r},{variants!r})")
            elif t=="fun":
                name=self.take();self.need("(");self.scope=[{}];self.seq=set();params=[]
                while self.peek()!=")":
                    param=self.take();self.need(":")
                    ptype=is_seq_type(self.skip_type({",",")"}))
                    params.append(self.bind(param))
                    if ptype:self.mark_seq(param)
                    if not self.accept(","):break
                self.need(")")
                if self.accept(":"):self.skip_type({"{"})
                self.emit(f"def {qname(name)}("+",".join(params)+"):")
                self.block()
            else:self.fail(f"unsupported declaration {t}")
            self.nl()
        return "\n".join(self.code)+"\n"

def environment(argv):
    return dict(globals(), **{
        "bytes":lambda x:L(x), "str":qstr, "print":qprint,
        "eprintln":lambda x:sys.stderr.buffer.write(bytes(x)+b"\n"),
        "list_fill":lambda n,v:L([v]*n), "push":lambda a,v:a.append(v),
        "extend":lambda a,b:a.extend(list(b) if a is b else b),
        "view":lambda a:a, "some":lambda a:a,
        "__fs_exists":lambda p:int(Path(os.fsdecode(p)).is_file()),
        "__fs_is_dir":lambda p:int(Path(os.fsdecode(p)).is_dir()),
        "__os_cwd":lambda:S(os.getcwd().encode("utf8")),
        "__os_pid":os.getpid, "__os_run":unsupported,
        "__os_unix_ms":lambda:int(time.time()*1000),
        "__os_getenv":lambda k:S(os.environ.get(os.fsdecode(k), "").encode("utf8")),
        "__gc_collect":lambda:0, "__gc_set_auto":lambda x:1, "__gc_stat":lambda k:0,
        "__os_platform":lambda:S(b"windows" if os.name=="nt" else b"linux"),
        "__os_args":lambda:L(S(x.encode("utf8")) for x in argv),
        "exit":sys.exit, "assert":qassert, "q_assert":qassert,
        "json":UnavailableModule(), "dopant_fetch":UnavailableModule(), "process":UnavailableModule(),
    })

def main():
    start=time.perf_counter()
    args=sys.argv[1:]
    if not args:raise SystemExit("usage: python bootstrap/seed.py --target windows -o build/seed.exe src/*.dp")
    if (ROOT/"dopant.json").exists() or (ROOT/"src"/"dopant.json").exists():
        raise SystemExit("bootstrap does not support dependency manifests")
    paths=[p for p in (ROOT/"src").glob("*.dp")
           if not (p.stem.endswith(("_test", "_test_windows", "_test_linux", "_test_macos", "_test_posix")))]
    # Fixed source order is only for the Python namespace; native compiler
    # uses the exact argv source list supplied by the caller.
    generated="".join(Translate(path).translate() for path in paths)
    # Hoist string constants so hot paths do not rebuild S() on every use.
    consts={}
    def share(m):
        return consts.setdefault(m.group(1),f"_K{len(consts)}")
    generated=re.sub(r"S\((b'(?:\\.|[^'\\])*'|b\"(?:\\.|[^\"\\])*\")\)",share,generated)
    if consts:generated="".join(f"{n}=S({lit})\n" for lit,n in consts.items())+generated
    output=ROOT/"build"/"seed-translated.py";output.parent.mkdir(exist_ok=True)
    output.write_text(generated,encoding="utf8")
    env=environment([str(ROOT/"build"/"seed.py"),*args])
    exec(compile(generated,str(output),"exec"),env)
    print(f"translated {len(paths)} live Dopant modules in {time.perf_counter()-start:.3f}s",flush=True)
    env["main"]()
    print(f"Python seed finished in {time.perf_counter()-start:.3f}s",flush=True)
if __name__=="__main__":main()
