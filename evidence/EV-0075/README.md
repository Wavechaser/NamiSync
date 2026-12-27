# O2 incomplete reference collection

The [checker](validation.json) failed the clean `411964fe` collection
on the Windows 11 Pro build 26300 reference machine with AC power and
CPython 3.15.2. Each installed bridge child (1–5) returned 2 instead
of 0. All reached the report and presentation markers, then exceeded
the 110-second scenario deadline waiting for exit. None published final
evidence. No bridge latency or WebView2 version is certified here.

During child three the owned dialog reported an unconfirmed pair list.
The benchmark has no such list, and its page lacked the host's counting
hook. The Node probe reproduced the missing function. [BUG-0523](../../docs/BUGS.md#bug-0523)
corrects that fixture. All five History children passed in isolation.
Discard the entire attempt for acceptance and repeat both cases on
one clean revision.
