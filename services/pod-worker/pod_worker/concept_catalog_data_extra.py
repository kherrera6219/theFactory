"""Concept catalog pattern definitions — Pod C (enterprise) and Pod D (math/functional)."""

from __future__ import annotations

from typing import Final

from .concept_catalog_data import ConceptPattern

# ---------------------------------------------------------------------------
# Pod C — Enterprise Languages (Java, C#, Scala, Kotlin)
# ---------------------------------------------------------------------------

_POD_C_JAVA: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "ENT-001-001", "class_patterns", "define_class", "Define class", r"\bclass\s+\w+"
    ),
    ConceptPattern(
        "ENT-001-002",
        "class_patterns",
        "inheritance",
        "Extend class",
        r"\bclass\s+\w+\s+extends\s+",
    ),
    ConceptPattern(
        "ENT-001-003",
        "class_patterns",
        "implement_interface",
        "Implement interface",
        r"\bimplements\s+\w+",
    ),
    ConceptPattern(
        "ENT-001-004",
        "class_patterns",
        "define_interface",
        "Define interface",
        r"\binterface\s+\w+",
    ),
    ConceptPattern(
        "ENT-002-001",
        "function_patterns",
        "define_method",
        "Define method",
        r"\b(?:public|private|protected)\s+(?:static\s+)?(?:void|int|String|boolean|long|double)\s+\w+\s*\(",
    ),
    ConceptPattern(
        "ENT-003-001", "error_handling", "try_catch", "Handle exceptions", r"\btry\s*\{"
    ),
    ConceptPattern(
        "ENT-003-002", "error_handling", "throw_exception", "Throw exception", r"\bthrow\s+new\s+"
    ),
    ConceptPattern(
        "ENT-004-001",
        "collection_patterns",
        "list_usage",
        "Use List collection",
        r"\bList\s*<|ArrayList\s*<|LinkedList\s*<",
    ),
    ConceptPattern(
        "ENT-004-002",
        "collection_patterns",
        "map_usage",
        "Use Map collection",
        r"\bMap\s*<|HashMap\s*<|TreeMap\s*<",
    ),
    ConceptPattern(
        "ENT-004-003",
        "collection_patterns",
        "stream_operations",
        "Use Stream API",
        r"\.stream\s*\(\)|\.parallelStream\s*\(",
    ),
    ConceptPattern(
        "ENT-005-001", "annotation_patterns", "annotation_usage", "Use annotation", r"@\w+"
    ),
    ConceptPattern(
        "ENT-006-001",
        "generics",
        "generic_class",
        "Define generic class",
        r"\bclass\s+\w+\s*<\s*\w+",
    ),
    ConceptPattern(
        "ENT-007-001",
        "concurrency",
        "thread_create",
        "Create thread",
        r"\bnew\s+Thread\b|\bExecutors\.\w+",
    ),
    ConceptPattern(
        "ENT-007-002",
        "concurrency",
        "synchronized_block",
        "Synchronize access",
        r"\bsynchronized\s*[\({]",
    ),
    ConceptPattern(
        "ENT-008-001", "module_patterns", "import_package", "Import package", r"\bimport\s+[\w.]+"
    ),
)

_POD_C_CSHARP: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "ENT-001-001", "class_patterns", "define_class", "Define class", r"\bclass\s+\w+"
    ),
    ConceptPattern(
        "ENT-001-002", "class_patterns", "inheritance", "Extend class", r"\bclass\s+\w+\s*:\s*\w+"
    ),
    ConceptPattern(
        "ENT-002-001",
        "function_patterns",
        "define_method",
        "Define method",
        r"\b(?:public|private|protected|internal)\s+(?:static\s+)?(?:void|int|string|bool|Task)\s+\w+\s*\(",
    ),
    ConceptPattern(
        "ENT-003-001", "error_handling", "try_catch", "Handle exceptions", r"\btry\s*\{"
    ),
    ConceptPattern(
        "ENT-006-001",
        "generics",
        "generic_class",
        "Define generic class",
        r"\bclass\s+\w+\s*<\s*\w+",
    ),
    ConceptPattern(
        "ENT-009-001", "async_patterns", "async_method", "Define async method", r"\basync\s+Task"
    ),
    ConceptPattern("ENT-009-002", "async_patterns", "await_result", "Await task", r"\bawait\s+"),
    ConceptPattern(
        "ENT-010-001",
        "linq_patterns",
        "linq_query",
        "LINQ query",
        r"\.Where\s*\(|\.Select\s*\(|\.OrderBy\s*\(",
    ),
)

_POD_C_SCALA: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "ENT-001-001", "class_patterns", "define_class", "Define class", r"\bclass\s+\w+"
    ),
    ConceptPattern(
        "ENT-011-001",
        "functional_patterns",
        "case_class",
        "Define case class",
        r"\bcase\s+class\s+\w+",
    ),
    ConceptPattern(
        "ENT-011-002", "functional_patterns", "pattern_match", "Pattern match", r"\bmatch\s*\{"
    ),
    ConceptPattern(
        "ENT-011-003", "functional_patterns", "define_trait", "Define trait", r"\btrait\s+\w+"
    ),
    ConceptPattern(
        "ENT-002-001", "function_patterns", "define_function", "Define function", r"\bdef\s+\w+"
    ),
    ConceptPattern(
        "ENT-011-004",
        "functional_patterns",
        "for_comprehension",
        "For comprehension",
        r"\bfor\s*\{.*yield\b",
    ),
)

_POD_C_KOTLIN: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "ENT-001-001", "class_patterns", "define_class", "Define class", r"\bclass\s+\w+"
    ),
    ConceptPattern(
        "ENT-012-001", "kotlin_patterns", "data_class", "Define data class", r"\bdata\s+class\s+\w+"
    ),
    ConceptPattern("ENT-012-002", "kotlin_patterns", "null_safety", "Null-safe access", r"\?\.|!!"),
    ConceptPattern(
        "ENT-012-003",
        "kotlin_patterns",
        "coroutine_launch",
        "Launch coroutine",
        r"\blaunch\s*\{|\basync\s*\{",
    ),
    ConceptPattern(
        "ENT-002-001", "function_patterns", "define_function", "Define function", r"\bfun\s+\w+"
    ),
    ConceptPattern(
        "ENT-009-001",
        "async_patterns",
        "suspend_function",
        "Define suspend function",
        r"\bsuspend\s+fun\b",
    ),
)

# ---------------------------------------------------------------------------
# Pod D — Mathematical & Functional Languages (MATLAB, R, Julia, Mathematica; Haskell/OCaml below)
# ---------------------------------------------------------------------------

_POD_D_MATLAB: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "MATH-001-001",
        "matrix_operations",
        "matrix_multiply",
        "Matrix multiplication",
        r"\*\s*\w+|mtimes\s*\(",
    ),
    ConceptPattern(
        "MATH-001-002",
        "matrix_operations",
        "transpose",
        "Transpose matrix",
        r"\w+['\"]|\btranspose\s*\(",
    ),
    ConceptPattern("MATH-001-003", "matrix_operations", "inverse", "Invert matrix", r"\binv\s*\("),
    ConceptPattern(
        "MATH-001-004", "matrix_operations", "determinant", "Compute determinant", r"\bdet\s*\("
    ),
    ConceptPattern(
        "MATH-002-001", "function_patterns", "define_function", "Define function", r"\bfunction\b"
    ),
    ConceptPattern(
        "MATH-003-001", "plotting", "plot_data", "Plot data", r"\bplot\s*\(|\bfigure\s*\("
    ),
    ConceptPattern(
        "MATH-004-001", "linear_algebra", "eigenvalues", "Compute eigenvalues", r"\beig\s*\("
    ),
    ConceptPattern(
        "MATH-004-002", "linear_algebra", "svd", "Singular value decomposition", r"\bsvd\s*\("
    ),
    ConceptPattern("MATH-005-001", "statistics", "mean_calc", "Calculate mean", r"\bmean\s*\("),
    ConceptPattern(
        "MATH-005-002", "statistics", "std_dev", "Calculate standard deviation", r"\bstd\s*\("
    ),
)

_POD_D_R: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "MATH-001-001", "matrix_operations", "matrix_multiply", "Matrix multiplication", r"%\*%"
    ),
    ConceptPattern(
        "MATH-002-001",
        "function_patterns",
        "define_function",
        "Define function",
        r"\w+\s*<-\s*function\s*\(",
    ),
    ConceptPattern(
        "MATH-003-001", "plotting", "plot_data", "Plot data", r"\bplot\s*\(|\bggplot\s*\("
    ),
    ConceptPattern(
        "MATH-006-001",
        "data_manipulation",
        "dataframe_ops",
        "DataFrame operations",
        r"\bdata\.frame\s*\(|\btibble\s*\(",
    ),
    ConceptPattern(
        "MATH-006-002", "data_manipulation", "pipe_operator", "Pipe operator", r"%>%|\|>"
    ),
    ConceptPattern(
        "MATH-006-003",
        "data_manipulation",
        "dplyr_verb",
        "dplyr verb",
        r"\bfilter\s*\(|\bmutate\s*\(|\bsummarise\s*\(|\bgroup_by\s*\(",
    ),
    ConceptPattern("MATH-005-001", "statistics", "mean_calc", "Calculate mean", r"\bmean\s*\("),
    ConceptPattern(
        "MATH-005-003", "statistics", "linear_model", "Fit linear model", r"\blm\s*\(|\bglm\s*\("
    ),
)

_POD_D_JULIA: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "MATH-002-001",
        "function_patterns",
        "define_function",
        "Define function",
        r"\bfunction\s+\w+",
    ),
    ConceptPattern(
        "MATH-007-001",
        "type_patterns",
        "define_struct",
        "Define struct",
        r"\bstruct\s+\w+|\bmutable\s+struct\b",
    ),
    ConceptPattern(
        "MATH-007-002",
        "type_patterns",
        "multiple_dispatch",
        "Multiple dispatch",
        r"\bfunction\s+\w+\s*\([^)]*::\w+",
    ),
    ConceptPattern(
        "MATH-001-001", "matrix_operations", "matrix_multiply", "Matrix multiplication", r"\*\s*\w+"
    ),
    ConceptPattern(
        "MATH-004-001",
        "linear_algebra",
        "eigenvalues",
        "Compute eigenvalues",
        r"\beigen\s*\(|\beigvals\s*\(",
    ),
    ConceptPattern(
        "MATH-003-001", "plotting", "plot_data", "Plot data", r"\bplot\s*\(|\bscatter\s*\("
    ),
)

_POD_D_MATHEMATICA: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "MATH-008-001",
        "symbolic",
        "symbolic_solve",
        "Symbolic equation solving",
        r"\bSolve\s*\[|\bDSolve\s*\[",
    ),
    ConceptPattern(
        "MATH-008-002",
        "symbolic",
        "simplify_expr",
        "Simplify expression",
        r"\bSimplify\s*\[|\bFullSimplify\s*\[",
    ),
    ConceptPattern(
        "MATH-008-003", "symbolic", "integrate", "Symbolic integration", r"\bIntegrate\s*\["
    ),
    ConceptPattern(
        "MATH-008-004", "symbolic", "differentiate", "Symbolic differentiation", r"\bD\s*\["
    ),
    ConceptPattern(
        "MATH-003-001", "plotting", "plot_data", "Plot data", r"\bPlot\s*\[|\bListPlot\s*\["
    ),
    ConceptPattern(
        "MATH-002-001",
        "function_patterns",
        "define_function",
        "Define function",
        r"\w+\s*\[.*\]\s*:=",
    ),
)


_POD_D_HASKELL: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "MATH-009-001",
        "type_patterns",
        "type_signature",
        "Declare function type signature",
        r"\w+\s*::\s*\S",
    ),
    ConceptPattern(
        "MATH-009-002",
        "pattern_matching",
        "case_expression",
        "Pattern match with case ... of",
        r"\bcase\s+\w+\s+of\b",
    ),
    ConceptPattern(
        "MATH-009-003",
        "type_patterns",
        "define_typeclass",
        "Define type class",
        r"\bclass\s+\w+.*\bwhere\b",
    ),
    ConceptPattern(
        "MATH-009-004",
        "type_patterns",
        "typeclass_instance",
        "Implement type class instance",
        r"\binstance\s+\w+.*\bwhere\b",
    ),
    ConceptPattern(
        "MATH-009-005",
        "type_patterns",
        "define_data",
        "Define algebraic data type",
        r"\bdata\s+\w+",
    ),
    ConceptPattern(
        "MATH-009-006",
        "function_patterns",
        "lambda",
        "Create anonymous lambda function",
        r"\\\s*\w+\s*->",
    ),
    ConceptPattern(
        "MATH-009-007",
        "list_operations",
        "list_comprehension",
        "List comprehension",
        r"\[\s*\w+\s*\|",
    ),
    ConceptPattern(
        "MATH-009-008",
        "async_patterns",
        "monadic_bind",
        "Monadic bind (>>=)",
        r">>=",
    ),
    ConceptPattern(
        "MATH-009-009",
        "module_patterns",
        "import_module",
        "Import module",
        r"^\s*import\s+(?:qualified\s+)?[\w.]+",
    ),
    ConceptPattern(
        "MATH-009-010",
        "async_patterns",
        "do_notation",
        "Monadic do-notation block",
        r"\bdo\s*$|\bdo\s*\n",
    ),
    ConceptPattern(
        "MATH-009-011",
        "function_patterns",
        "function_composition",
        "Compose functions with . operator",
        r"\w+\s+\.\s+\w+",
    ),
    ConceptPattern(
        "MATH-009-012",
        "function_patterns",
        "define_function",
        "Define top-level function",
        r"^\w+\s+\w+.*=\s*\S",
    ),
)

_POD_D_OCAML: Final[tuple[ConceptPattern, ...]] = (
    ConceptPattern(
        "MATH-010-001",
        "function_patterns",
        "define_function",
        "Define named function with let binding",
        r"\blet\s+\w+\s+\w+.*=",
    ),
    ConceptPattern(
        "MATH-010-002",
        "function_patterns",
        "recursive_function",
        "Define recursive function",
        r"\blet\s+rec\s+\w+",
    ),
    ConceptPattern(
        "MATH-010-003",
        "pattern_matching",
        "match_expression",
        "Pattern match expression",
        r"\bmatch\s+\w+\s+with\b",
    ),
    ConceptPattern(
        "MATH-010-004",
        "type_patterns",
        "define_type",
        "Define type alias or variant",
        r"\btype\s+\w+",
    ),
    ConceptPattern(
        "MATH-010-005",
        "module_patterns",
        "open_module",
        "Open module namespace",
        r"\bopen\s+[\w.]+",
    ),
    ConceptPattern(
        "MATH-010-006",
        "function_patterns",
        "pipe_operator",
        "Pipeline operator |>",
        r"\|>",
    ),
    ConceptPattern(
        "MATH-010-007",
        "error_handling",
        "exception_handling",
        "Handle exceptions with try ... with",
        r"\btry\b.*\bwith\b",
    ),
    ConceptPattern(
        "MATH-010-008",
        "module_patterns",
        "define_module",
        "Define module with struct ... end",
        r"\bmodule\s+\w+\s*=\s*struct\b",
    ),
    ConceptPattern(
        "MATH-010-009",
        "module_patterns",
        "functor",
        "Define or apply functor",
        r"\bfunctor\s*\(",
    ),
    ConceptPattern(
        "MATH-010-010",
        "function_patterns",
        "anonymous_function",
        "Create anonymous function with fun",
        r"\bfun\s+\w+\s*->",
    ),
    ConceptPattern(
        "MATH-010-011",
        "type_patterns",
        "option_type",
        "Use option type",
        r"\bSome\s*\(|\bNone\b|\boption\b",
    ),
)
