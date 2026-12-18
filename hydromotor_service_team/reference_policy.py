def reference_text(values):
    return ', '.join(sorted({value.strip() for value in values if value and value.strip()}))
