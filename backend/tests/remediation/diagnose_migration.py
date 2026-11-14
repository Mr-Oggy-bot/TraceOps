"""Emit sanitized migration diagnostic only; never exception SQL or secrets."""
from app.migrate import main
import json
try:
    main()
except Exception as exc:
    original=getattr(exc,'orig',None)
    print(json.dumps({'exception':type(exc).__name__,'driver':type(original).__name__,
                      'sqlstate':getattr(original,'sqlstate',None),
                      'placeholder_error': 'placeholder' in str(original).lower()}))
    raise SystemExit(1) from None
