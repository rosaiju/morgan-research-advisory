"""Stage 3 Step 4: 50 debugging TA-style questions (40 Python, 10 Java), written from scratch (no real student messages).
Each: student message (question + buggy code), the bug, a fixed version, executable tests (Python: asserts that call the
function; Java: statements inside main() of a Main class that call Solution.<method>, using check(cond)), a reference
answer and a rubric. verify_ta.py checks that every buggy version FAILS its tests and every fixed version PASSES.
Author: the Stage 3 agent (Claude Opus 5.5)."""

D = []


def py(name, ask, buggy, fixed, bug, tests, rubric):
    D.append({"lang": "python", "func": name, "ask": ask, "buggy": buggy.strip("\n"), "fixed": fixed.strip("\n"), "bug": bug,
              "tests": tests.strip("\n"), "rubric": rubric})


def jv(name, ask, buggy, fixed, bug, tests, rubric):
    D.append({"lang": "java", "func": name, "ask": ask, "buggy": buggy.strip("\n"), "fixed": fixed.strip("\n"), "bug": bug,
              "tests": tests.strip("\n"), "rubric": rubric})


py("binary_search", "My binary search goes into an infinite loop sometimes. Why?", '''
def binary_search(a, target):
    lo, hi = 0, len(a) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if a[mid] == target:
            return mid
        elif a[mid] < target:
            lo = mid
        else:
            hi = mid - 1
    return -1
''', '''
def binary_search(a, target):
    lo, hi = 0, len(a) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if a[mid] == target:
            return mid
        elif a[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
''', "lo = mid does not shrink the range when lo == mid; it must be lo = mid + 1.", '''
assert binary_search([1, 3, 5, 7], 7) == 3
assert binary_search([1, 3, 5, 7], 1) == 0
assert binary_search([1, 3, 5, 7], 4) == -1
assert binary_search([], 3) == -1
assert binary_search([2], 9) == -1
''', ["Identifies that `lo = mid` fails to shrink the search range (infinite loop when lo == mid)", "Fix: `lo = mid + 1`", "Explains with an example such as searching for a value larger than all elements"])

py("reverse_list", "This is supposed to reverse a linked list but it returns only one node.", '''
class Node:
    def __init__(self, val, next=None):
        self.val = val
        self.next = next

def reverse_list(head):
    prev = None
    cur = head
    while cur:
        cur.next = prev
        prev = cur
        cur = cur.next
    return prev
''', '''
class Node:
    def __init__(self, val, next=None):
        self.val = val
        self.next = next

def reverse_list(head):
    prev = None
    cur = head
    while cur:
        nxt = cur.next
        cur.next = prev
        prev = cur
        cur = nxt
    return prev
''', "cur.next is overwritten before it is saved, so cur = cur.next jumps to prev (None); save next first.", '''
def build(xs):
    h = None
    for x in reversed(xs):
        h = Node(x, h)
    return h
def to_list(h):
    out = []
    while h:
        out.append(h.val)
        h = h.next
    return out
assert to_list(reverse_list(build([1, 2, 3, 4]))) == [4, 3, 2, 1]
assert to_list(reverse_list(build([]))) == []
assert to_list(reverse_list(build([7]))) == [7]
''', ["Identifies that `cur.next` is overwritten before the next node is saved", "Fix: store `nxt = cur.next` before relinking and advance with `cur = nxt`", "Explains why the loop stops after one node"])

py("factorial", "My factorial function gives RecursionError for factorial(0).", '''
def factorial(n):
    if n == 1:
        return 1
    return n * factorial(n - 1)
''', '''
def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)
''', "The base case only handles n == 1, so n = 0 recurses forever into negatives; use n <= 1 (or n == 0).", '''
assert factorial(0) == 1
assert factorial(1) == 1
assert factorial(5) == 120
''', ["Base case misses n = 0 so recursion never terminates", "Fix base case to n <= 1 (or n == 0 returning 1)", "Notes 0! = 1"])

py("is_palindrome", "My palindrome checker says 'abca' is a palindrome. What's wrong?", '''
def is_palindrome(s):
    i, j = 0, len(s) - 1
    while i < j:
        if s[i] != s[j]:
            return False
        i += 1
        j -= 1
        return True
    return True
''', '''
def is_palindrome(s):
    i, j = 0, len(s) - 1
    while i < j:
        if s[i] != s[j]:
            return False
        i += 1
        j -= 1
    return True
''', "The `return True` is indented inside the loop, so it returns after comparing only the first pair.", '''
assert is_palindrome("abca") is False
assert is_palindrome("abba") is True
assert is_palindrome("racecar") is True
assert is_palindrome("") is True
assert is_palindrome("ab") is False
''', ["Identifies the `return True` inside the while loop", "Function returns after checking only the outer pair", "Fix: dedent the return so it runs after the loop"])

py("max_subarray", "Kadane's algorithm returns 0 for an array of all negative numbers, but the answer should be the largest element.", '''
def max_subarray(a):
    best = 0
    cur = 0
    for x in a:
        cur = max(0, cur + x)
        best = max(best, cur)
    return best
''', '''
def max_subarray(a):
    best = a[0]
    cur = a[0]
    for x in a[1:]:
        cur = max(x, cur + x)
        best = max(best, cur)
    return best
''', "Starting best at 0 and resetting cur to 0 allows an empty subarray; initialise with a[0] and use max(x, cur + x).", '''
assert max_subarray([-3, -1, -2]) == -1
assert max_subarray([1, -2, 3, 4, -1]) == 7
assert max_subarray([5]) == 5
assert max_subarray([-2, 1, -3, 4, -1, 2, 1, -5, 4]) == 6
''', ["Initialising best/cur to 0 effectively allows an empty subarray", "Fix: initialise with the first element and use cur = max(x, cur + x)", "Result is the largest element when all are negative"])

py("count_words", "I'm counting words in a list but every count comes out as 1.", '''
def count_words(words):
    counts = {}
    for w in words:
        counts[w] = 1
    return counts
''', '''
def count_words(words):
    counts = {}
    for w in words:
        counts[w] = counts.get(w, 0) + 1
    return counts
''', "counts[w] = 1 overwrites the count instead of incrementing it.", '''
assert count_words(["a", "b", "a"]) == {"a": 2, "b": 1}
assert count_words([]) == {}
assert count_words(["x"] * 4) == {"x": 4}
''', ["Assignment overwrites the count each time instead of incrementing", "Fix: counts[w] = counts.get(w, 0) + 1 (or Counter/defaultdict)"])

py("bubble_sort", "My bubble sort crashes with IndexError: list index out of range.", '''
def bubble_sort(a):
    n = len(a)
    for i in range(n):
        for j in range(n - i):
            if a[j] > a[j + 1]:
                a[j], a[j + 1] = a[j + 1], a[j]
    return a
''', '''
def bubble_sort(a):
    n = len(a)
    for i in range(n):
        for j in range(n - i - 1):
            if a[j] > a[j + 1]:
                a[j], a[j + 1] = a[j + 1], a[j]
    return a
''', "When i = 0, j reaches n - 1 and a[j + 1] is out of range; the inner loop must run to n - i - 1.", '''
assert bubble_sort([3, 1, 2]) == [1, 2, 3]
assert bubble_sort([]) == []
assert bubble_sort([5, 4, 3, 2, 1]) == [1, 2, 3, 4, 5]
assert bubble_sort([1]) == [1]
''', ["Inner loop accesses a[j+1] with j = n-1 (off by one)", "Fix: range(n - i - 1)"])

py("fib", "My memoized Fibonacci is still super slow for n=35.", '''
def fib(n, memo={}):
    if n < 2:
        return n
    result = fib(n - 1) + fib(n - 2)
    return result
''', '''
def fib(n, memo=None):
    if memo is None:
        memo = {}
    if n < 2:
        return n
    if n in memo:
        return memo[n]
    memo[n] = fib(n - 1, memo) + fib(n - 2, memo)
    return memo[n]
''', "The memo dict is never read or written, so it is still exponential; store results in memo and check it before recursing.", '''
import time
t = time.time()
assert fib(35) == 9227465
assert fib(90) == 2880067194370816120
assert fib(0) == 0 and fib(1) == 1 and fib(10) == 55
assert time.time() - t < 2.0
''', ["The memo is never checked or updated, so nothing is cached", "Fix: look up n in memo first and store each result", "Mentions avoiding the mutable default argument pitfall (optional but good)"])

py("remove_evens", "I'm removing even numbers from a list while looping and some evens stay.", '''
def remove_evens(a):
    for x in a:
        if x % 2 == 0:
            a.remove(x)
    return a
''', '''
def remove_evens(a):
    return [x for x in a if x % 2 != 0]
''', "Removing from a list while iterating over it skips the element after each removal; build a new list instead.", '''
assert remove_evens([2, 4, 6, 1]) == [1]
assert remove_evens([1, 2, 3, 4]) == [1, 3]
assert remove_evens([]) == []
''', ["Modifying a list while iterating over it skips elements", "Fix: build a new list (comprehension) or iterate over a copy"])

py("merge", "The merge step of my merge sort loses some elements.", '''
def merge(a, b):
    i = j = 0
    out = []
    while i < len(a) and j < len(b):
        if a[i] <= b[j]:
            out.append(a[i])
            i += 1
        else:
            out.append(b[j])
            j += 1
    return out
''', '''
def merge(a, b):
    i = j = 0
    out = []
    while i < len(a) and j < len(b):
        if a[i] <= b[j]:
            out.append(a[i])
            i += 1
        else:
            out.append(b[j])
            j += 1
    out.extend(a[i:])
    out.extend(b[j:])
    return out
''', "After one list runs out, the remaining elements of the other are never appended.", '''
assert merge([1, 3, 5], [2, 4]) == [1, 2, 3, 4, 5]
assert merge([], [1, 2]) == [1, 2]
assert merge([1, 2, 3], []) == [1, 2, 3]
''', ["Leftover elements of the non-exhausted list are dropped", "Fix: append the remaining a[i:] and b[j:] after the loop"])

py("find_max", "find_max returns the wrong answer when all numbers are negative.", '''
def find_max(a):
    best = 0
    for x in a:
        if x > best:
            best = x
    return best
''', '''
def find_max(a):
    best = a[0]
    for x in a[1:]:
        if x > best:
            best = x
    return best
''', "best starts at 0, which is larger than every negative number; start from the first element.", '''
assert find_max([-5, -2, -9]) == -2
assert find_max([3, 7, 2]) == 7
assert find_max([4]) == 4
''', ["Initial value 0 is wrong for all-negative lists", "Fix: initialise with a[0] (or -infinity)"])

py("sum_digits", "My recursive digit sum never stops for some inputs.", '''
def sum_digits(n):
    if n == 0:
        return 0
    return n % 10 + sum_digits(n / 10)
''', '''
def sum_digits(n):
    if n == 0:
        return 0
    return n % 10 + sum_digits(n // 10)
''', "n / 10 is float division, so n never becomes exactly 0 in the intended way; use integer division //.", '''
assert sum_digits(1234) == 10
assert sum_digits(0) == 0
assert sum_digits(9) == 9
''', ["`/` is float division in Python 3, so n becomes a float and the base case n == 0 is not reached properly", "Fix: use `n // 10`"])

py("insertion_sort", "My insertion sort doesn't fully sort the list.", '''
def insertion_sort(a):
    for i in range(1, len(a)):
        key = a[i]
        j = i - 1
        while j > 0 and a[j] > key:
            a[j + 1] = a[j]
            j -= 1
        a[j + 1] = key
    return a
''', '''
def insertion_sort(a):
    for i in range(1, len(a)):
        key = a[i]
        j = i - 1
        while j >= 0 and a[j] > key:
            a[j + 1] = a[j]
            j -= 1
        a[j + 1] = key
    return a
''', "The condition j > 0 never compares with a[0]; it must be j >= 0.", '''
assert insertion_sort([3, 2, 1]) == [1, 2, 3]
assert insertion_sort([2, 1]) == [1, 2]
assert insertion_sort([]) == []
assert insertion_sort([1, 5, 3, 0]) == [0, 1, 3, 5]
''', ["Loop condition `j > 0` skips comparing with index 0", "Fix: `j >= 0`", "Small example like [2, 1] shows the bug"])

py("is_balanced", "My bracket checker says '(]' is balanced.", '''
def is_balanced(s):
    stack = []
    for ch in s:
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack:
                return False
            stack.pop()
    return not stack
''', '''
def is_balanced(s):
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for ch in s:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack
''', "It pops without checking that the popped opener matches the closing bracket type.", '''
assert is_balanced("(]") is False
assert is_balanced("([]{})") is True
assert is_balanced("((") is False
assert is_balanced("") is True
assert is_balanced("([)]") is False
''', ["Does not check that the closing bracket matches the type of the popped opener", "Fix: map closers to openers and compare with the popped element"])

py("bfs_order", "My BFS visits some nodes twice and the order is wrong.", '''
from collections import deque
def bfs_order(graph, start):
    order = []
    q = deque([start])
    while q:
        u = q.pop()
        order.append(u)
        for v in graph[u]:
            q.append(v)
    return order
''', '''
from collections import deque
def bfs_order(graph, start):
    order = []
    seen = {start}
    q = deque([start])
    while q:
        u = q.popleft()
        order.append(u)
        for v in graph[u]:
            if v not in seen:
                seen.add(v)
                q.append(v)
    return order
''', "q.pop() takes from the right (stack/DFS behaviour) and there is no visited set, so nodes repeat; use popleft and mark visited.", '''
g = {0: [1, 2], 1: [0, 3], 2: [0, 3], 3: [1, 2]}
assert bfs_order(g, 0) == [0, 1, 2, 3]
assert bfs_order({0: []}, 0) == [0]
''', ["`pop()` removes from the wrong end (LIFO), so it is not BFS", "No visited set, so nodes are revisited (and cycles never end)", "Fix: `popleft()` and mark vertices visited when enqueued"])

py("gcd", "My gcd function returns the wrong value for gcd(12, 18).", '''
def gcd(a, b):
    while b:
        a = b
        b = a % b
    return a
''', '''
def gcd(a, b):
    while b:
        a, b = b, a % b
    return a
''', "a is overwritten before a % b is computed, so b becomes b % b = 0; update both simultaneously.", '''
assert gcd(12, 18) == 6
assert gcd(7, 3) == 1
assert gcd(10, 0) == 10
assert gcd(100, 75) == 25
''', ["Sequential assignment overwrites a before computing a % b", "Fix: simultaneous assignment a, b = b, a % b (or a temp variable)"])

py("two_sum", "My two-sum returns the same index twice, like [0, 0].", '''
def two_sum(nums, target):
    seen = {}
    for i, x in enumerate(nums):
        seen[x] = i
        if target - x in seen:
            return [seen[target - x], i]
    return None
''', '''
def two_sum(nums, target):
    seen = {}
    for i, x in enumerate(nums):
        if target - x in seen:
            return [seen[target - x], i]
        seen[x] = i
    return None
''', "The current element is inserted before the lookup, so it can pair with itself; check first, then insert.", '''
assert two_sum([3, 2, 4], 6) == [1, 2]
assert two_sum([2, 7, 11, 15], 9) == [0, 1]
assert two_sum([3, 3], 6) == [0, 1]
assert two_sum([1, 2], 10) is None
''', ["Element is added to the map before checking, so it can match itself", "Fix: look up target − x before inserting x"])

py("flatten", "My flatten function only flattens one level.", '''
def flatten(xs):
    out = []
    for x in xs:
        if isinstance(x, list):
            out.extend(x)
        else:
            out.append(x)
    return out
''', '''
def flatten(xs):
    out = []
    for x in xs:
        if isinstance(x, list):
            out.extend(flatten(x))
        else:
            out.append(x)
    return out
''', "It extends with the sublist itself instead of recursively flattening it.", '''
assert flatten([1, [2, [3, [4]]], 5]) == [1, 2, 3, 4, 5]
assert flatten([]) == []
assert flatten([[[]]]) == []
''', ["Nested lists deeper than one level are not flattened", "Fix: recurse on sublists (`out.extend(flatten(x))`)"])

py("count_inversions", "Counting pairs i<j with a[i]>a[j], my answer is double what it should be.", '''
def count_inversions(a):
    n = len(a)
    c = 0
    for i in range(n):
        for j in range(n):
            if a[i] > a[j]:
                c += 1
    return c
''', '''
def count_inversions(a):
    n = len(a)
    c = 0
    for i in range(n):
        for j in range(i + 1, n):
            if a[i] > a[j]:
                c += 1
    return c
''', "j ranges over all indices, so pairs with j < i are also counted; j must start at i + 1.", '''
assert count_inversions([2, 1]) == 1
assert count_inversions([3, 1, 2]) == 2
assert count_inversions([1, 2, 3]) == 0
assert count_inversions([3, 2, 1]) == 3
''', ["Inner loop does not enforce i < j", "Fix: `for j in range(i + 1, n)`"])

py("heap_push", "My min-heap insert breaks the heap property.", '''
def heap_push(h, x):
    h.append(x)
    i = len(h) - 1
    while i > 0:
        p = i // 2
        if h[i] < h[p]:
            h[i], h[p] = h[p], h[i]
            i = p
        else:
            break
''', '''
def heap_push(h, x):
    h.append(x)
    i = len(h) - 1
    while i > 0:
        p = (i - 1) // 2
        if h[i] < h[p]:
            h[i], h[p] = h[p], h[i]
            i = p
        else:
            break
''', "For a 0-based array the parent of i is (i - 1) // 2, not i // 2.", '''
import random
rng = random.Random(1)
for _ in range(50):
    h = []
    for x in [rng.randint(0, 100) for _ in range(30)]:
        heap_push(h, x)
    for i in range(1, len(h)):
        assert h[(i - 1) // 2] <= h[i]
''', ["Wrong parent index formula for a 0-based array", "Fix: parent = (i - 1) // 2"])

py("rotate", "Rotating a list right by k gives wrong results when k is bigger than the length.", '''
def rotate(a, k):
    return a[-k:] + a[:-k]
''', '''
def rotate(a, k):
    if not a:
        return a
    k %= len(a)
    return a[-k:] + a[:-k] if k else a[:]
''', "k is not reduced modulo len(a) (and k = 0 gives a[-0:] = whole list duplicated); use k %= len(a).", '''
assert rotate([1, 2, 3, 4], 1) == [4, 1, 2, 3]
assert rotate([1, 2, 3], 4) == [3, 1, 2]
assert rotate([1, 2, 3], 0) == [1, 2, 3]
assert rotate([], 3) == []
''', ["k larger than the length is not reduced modulo n", "k = 0 edge case: a[-0:] is the whole list", "Fix: k %= len(a) and handle k == 0 / empty list"])

py("matrix_transpose", "My transpose works for square matrices but crashes for a 2x3 one.", '''
def matrix_transpose(m):
    n = len(m)
    return [[m[j][i] for j in range(n)] for i in range(n)]
''', '''
def matrix_transpose(m):
    if not m:
        return []
    return [[m[j][i] for j in range(len(m))] for i in range(len(m[0]))]
''', "It uses the row count for both dimensions; the result needs len(m[0]) rows and len(m) columns.", '''
assert matrix_transpose([[1, 2, 3], [4, 5, 6]]) == [[1, 4], [2, 5], [3, 6]]
assert matrix_transpose([[1, 2], [3, 4]]) == [[1, 3], [2, 4]]
assert matrix_transpose([[7]]) == [[7]]
''', ["Uses the number of rows for both dimensions", "Fix: iterate columns over len(m[0]) and rows over len(m)"])

py("dedupe_sorted", "Removing duplicates from a sorted list, I lose the last element.", '''
def dedupe_sorted(a):
    out = []
    for i in range(len(a) - 1):
        if a[i] != a[i + 1]:
            out.append(a[i])
    return out
''', '''
def dedupe_sorted(a):
    out = []
    for x in a:
        if not out or out[-1] != x:
            out.append(x)
    return out
''', "The loop stops before the last element and never appends it.", '''
assert dedupe_sorted([1, 1, 2, 3, 3]) == [1, 2, 3]
assert dedupe_sorted([5]) == [5]
assert dedupe_sorted([]) == []
assert dedupe_sorted([2, 2, 2]) == [2]
''', ["Last element (or last run) is never appended", "Fix: compare with the last appended value, or append the final element"])

py("power", "My fast exponentiation gives wrong answers for odd exponents.", '''
def power(x, n):
    if n == 0:
        return 1
    half = power(x, n // 2)
    return half * half
''', '''
def power(x, n):
    if n == 0:
        return 1
    half = power(x, n // 2)
    return half * half if n % 2 == 0 else half * half * x
''', "For odd n the extra factor of x is missing.", '''
assert power(2, 10) == 1024
assert power(2, 5) == 32
assert power(3, 1) == 3
assert power(5, 0) == 1
''', ["Odd exponents lose one factor of x", "Fix: multiply by x when n is odd"])

py("char_freq_first_unique", "Finding the first non-repeating character, my code returns the wrong one.", '''
def char_freq_first_unique(s):
    seen = set()
    for ch in s:
        if ch not in seen:
            return ch
        seen.add(ch)
    return None
''', '''
from collections import Counter
def char_freq_first_unique(s):
    c = Counter(s)
    for ch in s:
        if c[ch] == 1:
            return ch
    return None
''', "It returns the first character not seen before, which is always s[0]; it needs full counts first, then a second pass.", '''
assert char_freq_first_unique("aabcb") == "c"
assert char_freq_first_unique("abc") == "a"
assert char_freq_first_unique("aabb") is None
assert char_freq_first_unique("") is None
''', ["Returns the first new character rather than one that appears exactly once", "Fix: count all characters first, then scan for count 1"])

py("quick_partition_sort", "My quicksort recursion never ends.", '''
def quick_partition_sort(a):
    if len(a) <= 1:
        return a
    pivot = a[0]
    left = [x for x in a if x <= pivot]
    right = [x for x in a if x > pivot]
    return quick_partition_sort(left) + quick_partition_sort(right)
''', '''
def quick_partition_sort(a):
    if len(a) <= 1:
        return a
    pivot = a[0]
    left = [x for x in a[1:] if x <= pivot]
    right = [x for x in a[1:] if x > pivot]
    return quick_partition_sort(left) + [pivot] + quick_partition_sort(right)
''', "The pivot stays inside `left`, so `left` can equal the whole list and the recursion never shrinks; exclude the pivot and add it back between the halves.", '''
assert quick_partition_sort([3, 1, 2]) == [1, 2, 3]
assert quick_partition_sort([2, 2, 1]) == [1, 2, 2]
assert quick_partition_sort([]) == []
assert quick_partition_sort([5, 4, 3, 2, 1]) == [1, 2, 3, 4, 5]
''', ["Pivot is included in the left partition, so the subproblem may not shrink", "Fix: partition a[1:] and place the pivot between the sorted parts"])

py("tree_height", "My tree height is off by one compared to the answer key (empty tree should be -1, leaf 0).", '''
class TreeNode:
    def __init__(self, val, left=None, right=None):
        self.val, self.left, self.right = val, left, right

def tree_height(t):
    if t is None:
        return 0
    return 1 + max(tree_height(t.left), tree_height(t.right))
''', '''
class TreeNode:
    def __init__(self, val, left=None, right=None):
        self.val, self.left, self.right = val, left, right

def tree_height(t):
    if t is None:
        return -1
    return 1 + max(tree_height(t.left), tree_height(t.right))
''', "With height measured in edges, the empty tree must return -1, not 0.", '''
assert tree_height(None) == -1
assert tree_height(TreeNode(1)) == 0
assert tree_height(TreeNode(1, TreeNode(2, TreeNode(3)))) == 2
''', ["Base case returns 0 for the empty tree, counting nodes instead of edges", "Fix: return -1 for None"])

py("is_bst", "My BST validator accepts a tree where a node in the left subtree is bigger than the root.", '''
class TreeNode:
    def __init__(self, val, left=None, right=None):
        self.val, self.left, self.right = val, left, right

def is_bst(t):
    if t is None:
        return True
    if t.left and t.left.val >= t.val:
        return False
    if t.right and t.right.val <= t.val:
        return False
    return is_bst(t.left) and is_bst(t.right)
''', '''
class TreeNode:
    def __init__(self, val, left=None, right=None):
        self.val, self.left, self.right = val, left, right

def is_bst(t, lo=float("-inf"), hi=float("inf")):
    if t is None:
        return True
    if not (lo < t.val < hi):
        return False
    return is_bst(t.left, lo, t.val) and is_bst(t.right, t.val, hi)
''', "It only compares each node with its direct children; every node must respect bounds from all its ancestors.", '''
bad = TreeNode(5, TreeNode(3, None, TreeNode(7)), TreeNode(8))
assert is_bst(bad) is False
good = TreeNode(5, TreeNode(3, TreeNode(1), TreeNode(4)), TreeNode(8))
assert is_bst(good) is True
assert is_bst(None) is True
''', ["Only checks parent–child pairs, not ancestor constraints", "Fix: pass down (low, high) bounds", "Gives a counterexample like 7 in the left subtree of 5"])

py("climb_stairs", "Number of ways to climb n stairs with steps of 1 or 2: my DP gives wrong answers.", '''
def climb_stairs(n):
    dp = [0] * (n + 1)
    dp[0] = 1
    for i in range(2, n + 1):
        dp[i] = dp[i - 1] + dp[i - 2]
    return dp[n]
''', '''
def climb_stairs(n):
    dp = [0] * (n + 1)
    dp[0] = 1
    if n >= 1:
        dp[1] = 1
    for i in range(2, n + 1):
        dp[i] = dp[i - 1] + dp[i - 2]
    return dp[n]
''', "dp[1] is never set (stays 0), so every later value is wrong.", '''
assert climb_stairs(1) == 1
assert climb_stairs(2) == 2
assert climb_stairs(5) == 8
assert climb_stairs(0) == 1
''', ["dp[1] base case is missing", "Fix: set dp[1] = 1 (when n >= 1)"])

py("queue_two_stacks", "My queue made of two stacks returns elements in the wrong order.", '''
class Queue:
    def __init__(self):
        self.inb, self.out = [], []
    def push(self, x):
        self.inb.append(x)
    def pop(self):
        while self.inb:
            self.out.append(self.inb.pop())
        return self.out.pop()

def queue_two_stacks(ops):
    q, res = Queue(), []
    for op in ops:
        if op[0] == "push":
            q.push(op[1])
        else:
            res.append(q.pop())
    return res
''', '''
class Queue:
    def __init__(self):
        self.inb, self.out = [], []
    def push(self, x):
        self.inb.append(x)
    def pop(self):
        if not self.out:
            while self.inb:
                self.out.append(self.inb.pop())
        return self.out.pop()

def queue_two_stacks(ops):
    q, res = Queue(), []
    for op in ops:
        if op[0] == "push":
            q.push(op[1])
        else:
            res.append(q.pop())
    return res
''', "It moves elements into the out stack even when out is not empty, putting newer elements on top of older ones; transfer only when out is empty.", '''
assert queue_two_stacks([("push", 1), ("push", 2), ("pop",), ("push", 3), ("pop",), ("pop",)]) == [1, 2, 3]
assert queue_two_stacks([("push", 5), ("pop",)]) == [5]
''', ["Transfers from the input stack even when the output stack is non-empty", "Fix: only transfer when the output stack is empty", "Explains the order violation with interleaved push/pop"])

py("anagram", "My anagram check says 'aab' and 'abb' are anagrams.", '''
def anagram(s, t):
    return set(s) == set(t)
''', '''
from collections import Counter
def anagram(s, t):
    return Counter(s) == Counter(t)
''', "Sets ignore how many times each letter appears; compare counts.", '''
assert anagram("aab", "abb") is False
assert anagram("listen", "silent") is True
assert anagram("", "") is True
assert anagram("a", "aa") is False
''', ["Using sets ignores letter multiplicity", "Fix: compare Counters or sorted strings"])

py("prefix_sums", "My range-sum using prefix sums is off by one element.", '''
def prefix_sums(a, l, r):
    p = [0] * len(a)
    p[0] = a[0]
    for i in range(1, len(a)):
        p[i] = p[i - 1] + a[i]
    return p[r] - p[l]
''', '''
def prefix_sums(a, l, r):
    p = [0] * (len(a) + 1)
    for i in range(len(a)):
        p[i + 1] = p[i] + a[i]
    return p[r + 1] - p[l]
''', "p[r] - p[l] excludes a[l]; with an inclusive range the sum is P[r+1] - P[l] using a prefix array with a leading 0.", '''
assert prefix_sums([1, 2, 3, 4], 1, 2) == 5
assert prefix_sums([1, 2, 3, 4], 0, 3) == 10
assert prefix_sums([5], 0, 0) == 5
''', ["Subtracting p[l] removes a[l] from an inclusive range", "Fix: prefix array with leading zero and P[r+1] − P[l] (or p[r] − p[l-1] with care for l = 0)"])

py("has_cycle", "My linked list cycle detection crashes with AttributeError on lists without a cycle.", '''
class Node:
    def __init__(self, val, next=None):
        self.val = val
        self.next = next

def has_cycle(head):
    slow = fast = head
    while fast:
        slow = slow.next
        fast = fast.next.next
        if slow is fast:
            return True
    return False
''', '''
class Node:
    def __init__(self, val, next=None):
        self.val = val
        self.next = next

def has_cycle(head):
    slow = fast = head
    while fast and fast.next:
        slow = slow.next
        fast = fast.next.next
        if slow is fast:
            return True
    return False
''', "fast.next.next fails when fast.next is None; the loop must also check fast.next.", '''
a, b, c = Node(1), Node(2), Node(3)
a.next, b.next = b, c
assert has_cycle(a) is False
c.next = a
assert has_cycle(a) is True
assert has_cycle(None) is False
assert has_cycle(Node(1)) is False
''', ["Dereferences fast.next.next without checking fast.next", "Fix: loop condition `while fast and fast.next`"])

py("sum_list", "This average function divides by zero for empty lists and gives wrong averages otherwise.", '''
def sum_list(a):
    total = 0
    for i in range(1, len(a)):
        total += a[i]
    return total / len(a)
''', '''
def sum_list(a):
    if not a:
        return 0.0
    total = 0
    for i in range(len(a)):
        total += a[i]
    return total / len(a)
''', "The loop starts at index 1 and skips a[0]; and an empty list divides by zero.", '''
assert sum_list([2, 4, 6]) == 4.0
assert sum_list([5]) == 5.0
assert sum_list([]) == 0.0
''', ["Loop skips the first element (range starts at 1)", "Empty list causes ZeroDivisionError; needs a guard", "Fix: range(len(a)) and handle empty input"])

py("lis_length", "Longest increasing subsequence DP returns 1 too often.", '''
def lis_length(a):
    if not a:
        return 0
    dp = [1] * len(a)
    for i in range(len(a)):
        for j in range(i):
            if a[j] < a[i]:
                dp[i] = dp[j] + 1
    return max(dp)
''', '''
def lis_length(a):
    if not a:
        return 0
    dp = [1] * len(a)
    for i in range(len(a)):
        for j in range(i):
            if a[j] < a[i]:
                dp[i] = max(dp[i], dp[j] + 1)
    return max(dp)
''', "dp[i] is overwritten by the last matching j instead of taking the maximum over all j.", '''
assert lis_length([10, 9, 2, 5, 3, 7, 101, 18]) == 4
assert lis_length([1, 5, 2, 3]) == 3
assert lis_length([1, 2, 3, 0, 4]) == 4
assert lis_length([]) == 0
assert lis_length([3, 2, 1]) == 1
''', ["Overwrites dp[i] with the last j instead of the best j", "Fix: dp[i] = max(dp[i], dp[j] + 1)"])

py("str_reverse_words", "Reversing the words of a sentence, I get extra spaces and reversed letters.", '''
def str_reverse_words(s):
    return s[::-1]
''', '''
def str_reverse_words(s):
    return " ".join(s.split()[::-1])
''', "s[::-1] reverses characters, not words; split into words, reverse the list and join.", '''
assert str_reverse_words("hello big world") == "world big hello"
assert str_reverse_words("one") == "one"
assert str_reverse_words("  a   b ") == "b a"
''', ["Reverses characters instead of word order", "Fix: split into words, reverse, join with single spaces"])

py("binary_to_int", "My binary string to integer converter gives the wrong number.", '''
def binary_to_int(s):
    total = 0
    for i, ch in enumerate(s):
        if ch == "1":
            total += 2 ** i
    return total
''', '''
def binary_to_int(s):
    total = 0
    for ch in s:
        total = total * 2 + (ch == "1")
    return total
''', "It weights the leftmost digit as 2^0; positions must be counted from the right (most significant bit first).", '''
assert binary_to_int("110") == 6
assert binary_to_int("1") == 1
assert binary_to_int("1011") == 11
assert binary_to_int("0") == 0
''', ["Bit weights are reversed: the leftmost digit is most significant", "Fix: use 2**(len(s)-1-i) or Horner's method total = total*2 + bit"])

py("min_coins", "Coin change: my DP returns infinity even when change is possible.", '''
def min_coins(coins, amount):
    INF = float("inf")
    dp = [INF] * (amount + 1)
    for a in range(1, amount + 1):
        for c in coins:
            if c <= a:
                dp[a] = min(dp[a], dp[a - c] + 1)
    return dp[amount] if dp[amount] != INF else -1
''', '''
def min_coins(coins, amount):
    INF = float("inf")
    dp = [INF] * (amount + 1)
    dp[0] = 0
    for a in range(1, amount + 1):
        for c in coins:
            if c <= a:
                dp[a] = min(dp[a], dp[a - c] + 1)
    return dp[amount] if dp[amount] != INF else -1
''', "dp[0] is never set to 0, so every value stays infinite.", '''
assert min_coins([1, 2, 5], 11) == 3
assert min_coins([2], 3) == -1
assert min_coins([1], 0) == 0
''', ["Base case dp[0] = 0 is missing", "Fix: set dp[0] = 0 before the loop"])

py("count_paths_grid", "Counting paths in an m x n grid moving right/down, I get 0.", '''
def count_paths_grid(m, n):
    dp = [[0] * n for _ in range(m)]
    for i in range(m):
        for j in range(n):
            if i > 0:
                dp[i][j] += dp[i - 1][j]
            if j > 0:
                dp[i][j] += dp[i][j - 1]
    return dp[m - 1][n - 1]
''', '''
def count_paths_grid(m, n):
    dp = [[0] * n for _ in range(m)]
    dp[0][0] = 1
    for i in range(m):
        for j in range(n):
            if i > 0:
                dp[i][j] += dp[i - 1][j]
            if j > 0:
                dp[i][j] += dp[i][j - 1]
    return dp[m - 1][n - 1]
''', "The start cell dp[0][0] is never set to 1, so all sums stay 0.", '''
assert count_paths_grid(3, 3) == 6
assert count_paths_grid(1, 1) == 1
assert count_paths_grid(2, 3) == 3
''', ["Missing base case dp[0][0] = 1", "Fix: initialise the start cell (or first row/column) to 1"])

py("selection_sort", "My selection sort swaps the wrong elements.", '''
def selection_sort(a):
    n = len(a)
    for i in range(n):
        m = i
        for j in range(i + 1, n):
            if a[j] < a[m]:
                m = j
            a[i], a[m] = a[m], a[i]
    return a
''', '''
def selection_sort(a):
    n = len(a)
    for i in range(n):
        m = i
        for j in range(i + 1, n):
            if a[j] < a[m]:
                m = j
        a[i], a[m] = a[m], a[i]
    return a
''', "The swap is inside the inner loop, so it swaps before the minimum is found; it must happen after the inner loop.", '''
assert selection_sort([3, 1, 2]) == [1, 2, 3]
assert selection_sort([4, 3, 2, 1]) == [1, 2, 3, 4]
assert selection_sort([2, 3, 1, 5, 4]) == [1, 2, 3, 4, 5]
assert selection_sort([]) == []
''', ["Swap is indented inside the inner loop", "Fix: perform the swap once after the minimum is found"])

# ------------------------------------------------------------------ Java (10)

jv("sumArray", "My Java sum function throws ArrayIndexOutOfBoundsException.", '''
class Solution {
    static int sumArray(int[] a) {
        int s = 0;
        for (int i = 0; i <= a.length; i++) {
            s += a[i];
        }
        return s;
    }
}
''', '''
class Solution {
    static int sumArray(int[] a) {
        int s = 0;
        for (int i = 0; i < a.length; i++) {
            s += a[i];
        }
        return s;
    }
}
''', "The condition i <= a.length reads one element past the end; use i < a.length.", '''
check(Solution.sumArray(new int[]{1, 2, 3}) == 6);
check(Solution.sumArray(new int[]{}) == 0);
check(Solution.sumArray(new int[]{-5}) == -5);
''', ["Loop condition `<=` goes one past the last index", "Fix: `i < a.length`"])

jv("isPalindrome", "My Java palindrome check returns false for \"level\".", '''
class Solution {
    static boolean isPalindrome(String s) {
        String r = new StringBuilder(s).reverse().toString();
        return r == s;
    }
}
''', '''
class Solution {
    static boolean isPalindrome(String s) {
        String r = new StringBuilder(s).reverse().toString();
        return r.equals(s);
    }
}
''', "== compares object references, not string contents; use equals().", '''
check(Solution.isPalindrome("level"));
check(!Solution.isPalindrome("java"));
check(Solution.isPalindrome(""));
''', ["`==` compares references for Strings in Java", "Fix: use `.equals()`"])

jv("average", "My Java average of 1 and 2 comes out as 1.0 instead of 1.5.", '''
class Solution {
    static double average(int[] a) {
        int sum = 0;
        for (int x : a) sum += x;
        return sum / a.length;
    }
}
''', '''
class Solution {
    static double average(int[] a) {
        int sum = 0;
        for (int x : a) sum += x;
        return (double) sum / a.length;
    }
}
''', "sum / a.length is integer division, truncated before converting to double; cast one operand to double.", '''
check(Math.abs(Solution.average(new int[]{1, 2}) - 1.5) < 1e-9);
check(Math.abs(Solution.average(new int[]{4, 4, 5}) - 13.0 / 3) < 1e-9);
''', ["Integer division truncates the result", "Fix: cast to double before dividing"])

jv("maxValue", "Finding the max in a Java array returns 0 for {-3, -7}.", '''
class Solution {
    static int maxValue(int[] a) {
        int best = 0;
        for (int x : a) if (x > best) best = x;
        return best;
    }
}
''', '''
class Solution {
    static int maxValue(int[] a) {
        int best = a[0];
        for (int x : a) if (x > best) best = x;
        return best;
    }
}
''', "best starts at 0, which beats all negative values; start with a[0] (or Integer.MIN_VALUE).", '''
check(Solution.maxValue(new int[]{-3, -7}) == -3);
check(Solution.maxValue(new int[]{1, 9, 2}) == 9);
''', ["Initial value 0 is wrong for all-negative arrays", "Fix: initialise with a[0] or Integer.MIN_VALUE"])

jv("countChar", "Counting how many times a char appears, my Java method always returns 0 or 1.", '''
class Solution {
    static int countChar(String s, char c) {
        int count = 0;
        for (int i = 0; i < s.length(); i++) {
            if (s.charAt(i) == c) {
                count = 1;
            }
        }
        return count;
    }
}
''', '''
class Solution {
    static int countChar(String s, char c) {
        int count = 0;
        for (int i = 0; i < s.length(); i++) {
            if (s.charAt(i) == c) {
                count++;
            }
        }
        return count;
    }
}
''', "count = 1 sets the value instead of incrementing it.", '''
check(Solution.countChar("banana", 'a') == 3);
check(Solution.countChar("xyz", 'a') == 0);
check(Solution.countChar("aa", 'a') == 2);
''', ["Assigns 1 instead of incrementing", "Fix: `count++`"])

jv("binarySearch", "My Java binary search fails to find the last element.", '''
class Solution {
    static int binarySearch(int[] a, int t) {
        int lo = 0, hi = a.length - 1;
        while (lo < hi) {
            int mid = lo + (hi - lo) / 2;
            if (a[mid] == t) return mid;
            if (a[mid] < t) lo = mid + 1; else hi = mid - 1;
        }
        return -1;
    }
}
''', '''
class Solution {
    static int binarySearch(int[] a, int t) {
        int lo = 0, hi = a.length - 1;
        while (lo <= hi) {
            int mid = lo + (hi - lo) / 2;
            if (a[mid] == t) return mid;
            if (a[mid] < t) lo = mid + 1; else hi = mid - 1;
        }
        return -1;
    }
}
''', "With a closed interval [lo, hi] the loop must run while lo <= hi; lo < hi skips the case where one candidate is left.", '''
check(Solution.binarySearch(new int[]{1, 3, 5, 7}, 7) == 3);
check(Solution.binarySearch(new int[]{1, 3, 5, 7}, 1) == 0);
check(Solution.binarySearch(new int[]{4}, 4) == 0);
check(Solution.binarySearch(new int[]{1, 3}, 2) == -1);
''', ["Loop condition `lo < hi` stops before checking the last remaining candidate", "Fix: `lo <= hi` for the closed interval"])

jv("reverseArray", "Reversing an array in place in Java, the array ends up unchanged.", '''
class Solution {
    static void reverseArray(int[] a) {
        for (int i = 0; i < a.length; i++) {
            int tmp = a[i];
            a[i] = a[a.length - 1 - i];
            a[a.length - 1 - i] = tmp;
        }
    }
}
''', '''
class Solution {
    static void reverseArray(int[] a) {
        for (int i = 0; i < a.length / 2; i++) {
            int tmp = a[i];
            a[i] = a[a.length - 1 - i];
            a[a.length - 1 - i] = tmp;
        }
    }
}
''', "The loop runs over the whole array, so every pair is swapped twice and restored; stop at a.length / 2.", '''
int[] x = {1, 2, 3, 4, 5};
Solution.reverseArray(x);
check(java.util.Arrays.equals(x, new int[]{5, 4, 3, 2, 1}));
int[] y = {1, 2};
Solution.reverseArray(y);
check(java.util.Arrays.equals(y, new int[]{2, 1}));
''', ["Loop goes over the full length so each pair is swapped back", "Fix: iterate only to a.length / 2"])

jv("fib", "My Java Fibonacci overflows and gives a negative number for n = 50.", '''
class Solution {
    static long fib(int n) {
        int a = 0, b = 1;
        for (int i = 0; i < n; i++) {
            int t = a + b;
            a = b;
            b = t;
        }
        return a;
    }
}
''', '''
class Solution {
    static long fib(int n) {
        long a = 0, b = 1;
        for (int i = 0; i < n; i++) {
            long t = a + b;
            a = b;
            b = t;
        }
        return a;
    }
}
''', "The intermediate values are ints, which overflow past 2^31 - 1; use long throughout.", '''
check(Solution.fib(50) == 12586269025L);
check(Solution.fib(0) == 0);
check(Solution.fib(10) == 55);
''', ["int variables overflow for large n", "Fix: use long for a, b and t"])

jv("containsDuplicate", "My Java duplicate check says {1, 2, 3} has a duplicate.", '''
class Solution {
    static boolean containsDuplicate(int[] a) {
        for (int i = 0; i < a.length; i++)
            for (int j = 0; j < a.length; j++)
                if (a[i] == a[j]) return true;
        return false;
    }
}
''', '''
class Solution {
    static boolean containsDuplicate(int[] a) {
        java.util.HashSet<Integer> seen = new java.util.HashSet<>();
        for (int x : a) {
            if (!seen.add(x)) return true;
        }
        return false;
    }
}
''', "j also equals i, so every element matches itself; compare only j != i (better: a HashSet).", '''
check(!Solution.containsDuplicate(new int[]{1, 2, 3}));
check(Solution.containsDuplicate(new int[]{1, 2, 1}));
check(!Solution.containsDuplicate(new int[]{}));
''', ["Compares each element with itself (i == j)", "Fix: require j != i / start j at i + 1, or use a HashSet"])

jv("stackPopAll", "My Java stack pops in the wrong order -- I used a Queue.", '''
class Solution {
    static int[] stackPopAll(int[] pushes) {
        java.util.Queue<Integer> s = new java.util.LinkedList<>();
        for (int x : pushes) s.add(x);
        int[] out = new int[pushes.length];
        for (int i = 0; i < out.length; i++) out[i] = s.remove();
        return out;
    }
}
''', '''
class Solution {
    static int[] stackPopAll(int[] pushes) {
        java.util.Deque<Integer> s = new java.util.ArrayDeque<>();
        for (int x : pushes) s.push(x);
        int[] out = new int[pushes.length];
        for (int i = 0; i < out.length; i++) out[i] = s.pop();
        return out;
    }
}
''', "A Queue is FIFO; a stack needs LIFO, e.g. Deque with push/pop.", '''
check(java.util.Arrays.equals(Solution.stackPopAll(new int[]{1, 2, 3}), new int[]{3, 2, 1}));
check(java.util.Arrays.equals(Solution.stackPopAll(new int[]{}), new int[]{}));
''', ["Queue gives FIFO order but a stack must be LIFO", "Fix: use a Deque (ArrayDeque) with push/pop (or Stack)"])
