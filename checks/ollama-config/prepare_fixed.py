from pathlib import Path

root = Path('/usr/local/lib/python3.7/site-packages')
for module, old, new in [
    ('pricing', 'rate + 4999', 'rate + 5000'),
    ('timeline', '(rule[3], -rule[4])', '(rule[3], rule[4])'),
    ('routing', '(candidate[1], candidate[0], candidate[2]) < (best[1], best[0], best[2])', 'candidate < best'),
    ('inventory', "'ship' and quantity < available", "'ship' and quantity <= available"),
]:
    path = root / (module + '.py')
    text = path.read_text()
    assert text.count(old) == 1
    path.write_text(text.replace(old, new))
