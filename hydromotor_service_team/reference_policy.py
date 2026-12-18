def reference_text(values):
    return ', '.join(sorted({value.strip() for value in values if value and value.strip()}))


def duplicate_note(note, refs):
    text = ' '.join((note or '').split())
    return bool(text and refs and any(
        text in (ref, 'По сервизен протокол ' + ref)
        for ref in refs.split(', ') if ref.startswith('SRV-') and ref[4:].isdigit()
    ))
