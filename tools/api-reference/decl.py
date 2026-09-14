"""Reading C++ declarations out of the vendor's headers and pages: one module, so a type's page and a
type the headers alone declare are outlined by the same function."""
import re

_COMMENT_OR_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?\*/', re.S)
_PREPROCESSOR = re.compile(r'^[ \t]*#(?:\\\n|[^\n])*', re.M)
# A parameter list's close, its qualifiers and a constructor's initialiser list, then a body's open.
_BODY_OPEN = re.compile(r'\)\s*(?:const\b\s*)?(?:noexcept\b\s*(?:\([^()]*\))?\s*)?(?:override\b\s*)?(?:final\b\s*)?'
                        r'(?::(?:[^{};()]|\([^()]*\))*?)?\{')


def strip_comments(text):
    """Comments become spaces and newlines stay, so offsets and line numbers still hold."""
    return _COMMENT_OR_STRING.sub(
        lambda m: m.group(0) if m.group(0)[0] in '"\'' else re.sub(r'[^\n]', ' ', m.group(0)), text)


def mask_preprocessor(text):
    """Preprocessor lines become spaces, for brace matching: `#if` branches may each open a brace."""
    return _PREPROCESSOR.sub(lambda m: re.sub(r'[^\n]', ' ', m.group(0)), text)


def matching_brace(text, open_at):
    """The offset of the brace that closes the one at `open_at`, or None."""
    depth = 0
    for i in range(open_at, len(text)):
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return i
    return None


def outline(declaration):
    """A declaration as a reader needs it: members, constructor and method signatures, enumerators and
    preprocessor conditions, one per line, with function bodies and initialiser lists removed.

    `__aicore__ DataCopyExtParams(const uint16_t count, ...) : blockCount(count), ... {}` becomes
    `__aicore__ DataCopyExtParams(const uint16_t count, ...);`: the argument order is what a caller
    writing `{1, n * sizeof(float), 0, 0, 0}` needs, and the body is not.
    """
    text = strip_comments(declaration)
    masked = mask_preprocessor(text)
    position = 0
    while True:
        match = _BODY_OPEN.search(masked, position)
        if not match:
            break
        close = matching_brace(masked, match.end() - 1)
        if close is None:
            break
        # Keep the `)`, drop the qualifiers' neighbour initialiser list and the body, end with `;`.
        cut_from = match.start() + 1
        kept = text[match.start() + 1: match.end() - 1]
        kept = re.sub(r':(?:[^{};()]|\([^()]*\))*$', '', kept.rstrip()) if ':' in kept else kept
        # Where the signature's branches close between the `)` and the body (`#endif`), the `;` ends
        # the signature and the preprocessor line stays on its own.
        replacement = ';' + kept.rstrip() if '#' in kept else kept.rstrip() + ';'
        pad = ' ' * (close + 1 - cut_from - len(replacement))
        if len(pad) < 0:
            break
        # Replace in place with the same length so offsets into `masked` stay valid.
        text = text[:cut_from] + replacement + pad + text[close + 1:]
        masked = masked[:cut_from] + replacement + pad + masked[close + 1:]
        position = cut_from + len(replacement)
    lines = [' '.join(line.split()) for line in text.splitlines()]
    lines = [re.sub(r';\s*;$', ';', line) for line in lines if line.strip()]
    return '\n'.join(lines)


def clip_lines(text, limit):
    """Whole lines while they fit in `limit` bytes, then how many more the body holds."""
    lines, kept, used = text.split('\n'), [], 0
    for line in lines:
        cost = len(line.encode()) + 1
        if used + cost > limit - 48:
            break
        kept.append(line)
        used += cost
    if len(kept) == len(lines):
        return text
    return '\n'.join(kept + [f"(... {len(lines) - len(kept)} more lines, every one in the body)"])
