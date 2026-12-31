"""The files each module's accepted calls need to compile under Codon (nemik:W3177).

A module's import cone, read from the source. tools/codon_programs.py --write regenerates this,
and tests/test_codon_programs.py fails when it is stale.
"""

CODON_CONES = {
    "ageing": [
        "src/nemik/__init__.py",
        "src/nemik/ageing.py",
    ],
    "apischema": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/apischema.py",
        "src/nemik/jsonarena.py",
        "src/nemik/jsonparse.py",
        "src/nemik/manifest.py",
        "src/nemik/schemagen.py",
    ],
    "ask": [
        "src/nemik/__init__.py",
        "src/nemik/ask.py",
    ],
    "ask_cli": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/ask.py",
        "src/nemik/ask_cli.py",
        "src/nemik/flags.py",
        "src/nemik/say.py",
        "src/nemik/shellquote.py",
        "src/nemik/spawn.py",
        "src/nemik/tracker.py",
        "src/nemik/work.py",
    ],
    "balanceratio": [
        "src/nemik/__init__.py",
        "src/nemik/balanceratio.py",
    ],
    "baselinetop": [
        "src/nemik/__init__.py",
        "src/nemik/baselinetop.py",
        "src/nemik/tracker.py",
    ],
    "buildcost": [
        "src/nemik/__init__.py",
        "src/nemik/buildcost.py",
    ],
    "cardcritical": [
        "src/nemik/__init__.py",
        "src/nemik/cardcritical.py",
    ],
    "cardflags": [
        "src/nemik/__init__.py",
        "src/nemik/cardflags.py",
    ],
    "cardhealth": [
        "src/nemik/__init__.py",
        "src/nemik/cardhealth.py",
    ],
    "cardrank": [
        "src/nemik/__init__.py",
        "src/nemik/cardrank.py",
    ],
    "cardseries": [
        "src/nemik/__init__.py",
        "src/nemik/cardseries.py",
        "src/nemik/clock.py",
    ],
    "cardweather": [
        "src/nemik/__init__.py",
        "src/nemik/cardweather.py",
    ],
    "climate": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
    ],
    "clock": [
        "src/nemik/__init__.py",
        "src/nemik/clock.py",
    ],
    "collapse": [
        "src/nemik/__init__.py",
        "src/nemik/collapse.py",
    ],
    "commitmentpace": [
        "src/nemik/__init__.py",
        "src/nemik/commitmentpace.py",
        "src/nemik/ratchetpace.py",
        "src/nemik/tracker.py",
    ],
    "commitqueue": [
        "src/nemik/__init__.py",
        "src/nemik/commitqueue.py",
        "src/nemik/tracker.py",
    ],
    "cones": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/cones.py",
    ],
    "connectors": [
        "src/nemik/__init__.py",
        "src/nemik/connectors.py",
    ],
    "core.chains": [
        "src/nemik/__init__.py",
        "src/nemik/core/chains.py",
    ],
    "core.text": [
        "src/nemik/__init__.py",
        "src/nemik/core/text.py",
    ],
    "core.treemap": [
        "src/nemik/__init__.py",
        "src/nemik/core/treemap.py",
    ],
    "costseries": [
        "src/nemik/__init__.py",
        "src/nemik/commitmentpace.py",
        "src/nemik/costseries.py",
        "src/nemik/landcost.py",
        "src/nemik/ratchetpace.py",
        "src/nemik/tracker.py",
    ],
    "courier": [
        "src/nemik/__init__.py",
        "src/nemik/courier.py",
    ],
    "delivery": [
        "src/nemik/__init__.py",
        "src/nemik/delivery.py",
    ],
    "digest": [
        "src/nemik/__init__.py",
        "src/nemik/digest.py",
    ],
    "drift": [
        "src/nemik/__init__.py",
        "src/nemik/drift.py",
    ],
    "duepast": [
        "src/nemik/__init__.py",
        "src/nemik/duepast.py",
    ],
    "edgeletters": [
        "src/nemik/__init__.py",
        "src/nemik/edgeletters.py",
    ],
    "editverbs": [
        "src/nemik/__init__.py",
        "src/nemik/editverbs.py",
    ],
    "endpointurl": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/endpointurl.py",
        "src/nemik/hostroot.py",
    ],
    "events": [
        "src/nemik/__init__.py",
        "src/nemik/events.py",
    ],
    "exact": [
        "src/nemik/__init__.py",
        "src/nemik/exact.py",
        "src/nemik/num.codon",
        "src/nemik/num.py",
    ],
    "exportcli": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/exportcli.py",
        "src/nemik/exportcompat.py",
        "src/nemik/exportv2.py",
        "src/nemik/exportwire.py",
        "src/nemik/flags.py",
        "src/nemik/jsonarena.py",
        "src/nemik/queuefiles.py",
        "src/nemik/say.py",
        "src/nemik/tracker.py",
        "src/nemik/urnbase.py",
        "src/nemik/withheld.py",
    ],
    "exportwire": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/exportv2.py",
        "src/nemik/exportwire.py",
    ],
    "flags": [
        "src/nemik/__init__.py",
        "src/nemik/flags.py",
    ],
    "flow": [
        "src/nemik/__init__.py",
        "src/nemik/exact.py",
        "src/nemik/flow.py",
        "src/nemik/num.codon",
        "src/nemik/num.py",
    ],
    "forecastshingle": [
        "src/nemik/__init__.py",
        "src/nemik/forecastshingle.py",
    ],
    "g0rows": [
        "src/nemik/__init__.py",
        "src/nemik/g0rows.py",
    ],
    "gatecost": [
        "src/nemik/__init__.py",
        "src/nemik/gatecost.py",
        "src/nemik/tracker.py",
    ],
    "histdocs": [
        "src/nemik/__init__.py",
        "src/nemik/histdocs.py",
    ],
    "hookplace": [
        "src/nemik/__init__.py",
        "src/nemik/hookplace.py",
        "src/nemik/tracker.py",
    ],
    "hookread": [
        "src/nemik/__init__.py",
        "src/nemik/hookplace.py",
        "src/nemik/hookread.py",
        "src/nemik/tracker.py",
    ],
    "hostapply": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/clock.py",
        "src/nemik/hostapply.py",
        "src/nemik/jsonarena.py",
        "src/nemik/jsonparse.py",
        "src/nemik/marks.py",
        "src/nemik/tracker.py",
    ],
    "hostroot": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/hostroot.py",
    ],
    "icswrite": [
        "src/nemik/__init__.py",
        "src/nemik/icswrite.py",
    ],
    "idle": [
        "src/nemik/__init__.py",
        "src/nemik/clock.py",
        "src/nemik/idle.py",
    ],
    "impasse": [
        "src/nemik/__init__.py",
        "src/nemik/impasse.py",
    ],
    "inbound_issues": [
        "src/nemik/__init__.py",
        "src/nemik/inbound_issues.py",
        "src/nemik/tracker.py",
    ],
    "issues": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/cards.py",
        "src/nemik/issues.py",
        "src/nemik/mirror.py",
        "src/nemik/projection.py",
        "src/nemik/tracker.py",
    ],
    "jsonarena": [
        "src/nemik/__init__.py",
        "src/nemik/jsonarena.py",
    ],
    "jsonparse": [
        "src/nemik/__init__.py",
        "src/nemik/jsonarena.py",
        "src/nemik/jsonparse.py",
    ],
    "landcost": [
        "src/nemik/__init__.py",
        "src/nemik/landcost.py",
    ],
    "landings": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/hostroot.py",
        "src/nemik/landings.py",
    ],
    "landpace": [
        "src/nemik/__init__.py",
        "src/nemik/landpace.py",
    ],
    "languish": [
        "src/nemik/__init__.py",
        "src/nemik/languish.py",
    ],
    "lastgood": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/lastgood.py",
    ],
    "ledgersummary": [
        "src/nemik/__init__.py",
        "src/nemik/ledgersummary.py",
    ],
    "letters": [
        "src/nemik/__init__.py",
        "src/nemik/letters.py",
        "src/nemik/tracker.py",
    ],
    "logactivities": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/hostroot.py",
        "src/nemik/logactivities.py",
    ],
    "luthenseries": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/luthenseries.py",
    ],
    "marks": [
        "src/nemik/__init__.py",
        "src/nemik/clock.py",
        "src/nemik/jsonarena.py",
        "src/nemik/jsonparse.py",
        "src/nemik/marks.py",
    ],
    "mirrorreq": [
        "src/nemik/__init__.py",
        "src/nemik/mirror.py",
        "src/nemik/mirrorreq.py",
        "src/nemik/tracker.py",
    ],
    "netforecast": [
        "src/nemik/__init__.py",
        "src/nemik/netforecast.py",
    ],
    "num": [
        "src/nemik/__init__.py",
        "src/nemik/num.codon",
        "src/nemik/num.py",
    ],
    "otlpwire": [
        "src/nemik/__init__.py",
        "src/nemik/otlpwire.py",
    ],
    "pacecli": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/clock.py",
        "src/nemik/hostroot.py",
        "src/nemik/pacecli.py",
        "src/nemik/pacepublish.py",
        "src/nemik/queuefiles.py",
        "src/nemik/rebaselines.py",
    ],
    "pacepublish": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/clock.py",
        "src/nemik/hostroot.py",
        "src/nemik/pacepublish.py",
        "src/nemik/rebaselines.py",
    ],
    "pacerun": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/clock.py",
        "src/nemik/hostroot.py",
        "src/nemik/pacepublish.py",
        "src/nemik/pacerun.py",
        "src/nemik/pacewrite.py",
        "src/nemik/ratchetpace.py",
        "src/nemik/ratchetseries.py",
        "src/nemik/rebaselines.py",
        "src/nemik/tracker.py",
    ],
    "pacewiden": [
        "src/nemik/__init__.py",
        "src/nemik/pacewiden.py",
        "src/nemik/ratchetpace.py",
        "src/nemik/ratchetseries.py",
        "src/nemik/tracker.py",
    ],
    "pacewrite": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/clock.py",
        "src/nemik/hostroot.py",
        "src/nemik/pacepublish.py",
        "src/nemik/pacewrite.py",
        "src/nemik/ratchetpace.py",
        "src/nemik/rebaselines.py",
    ],
    "packaged": [
        "src/nemik/__init__.py",
        "src/nemik/packaged.py",
    ],
    "passcount": [
        "src/nemik/__init__.py",
        "src/nemik/passcount.py",
    ],
    "paydownrank": [
        "src/nemik/__init__.py",
        "src/nemik/paydownrank.py",
    ],
    "pdfviews": [
        "src/nemik/__init__.py",
        "src/nemik/pdfviews.py",
    ],
    "pending": [
        "src/nemik/__init__.py",
        "src/nemik/pending.py",
    ],
    "pins": [
        "src/nemik/__init__.py",
        "src/nemik/flags.py",
        "src/nemik/jsonarena.py",
        "src/nemik/pins.py",
        "src/nemik/queuefiles.py",
        "src/nemik/say.py",
        "src/nemik/shellquote.py",
        "src/nemik/spawn.py",
        "src/nemik/tomlreader.py",
    ],
    "pollevents": [
        "src/nemik/__init__.py",
        "src/nemik/events.py",
        "src/nemik/pollevents.py",
        "src/nemik/tracker.py",
    ],
    "preview": [
        "src/nemik/__init__.py",
        "src/nemik/preview.py",
    ],
    "projection": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/cards.py",
        "src/nemik/projection.py",
    ],
    "queuefiles": [
        "src/nemik/__init__.py",
        "src/nemik/queuefiles.py",
    ],
    "ratchetpace": [
        "src/nemik/__init__.py",
        "src/nemik/ratchetpace.py",
    ],
    "ratchetseries": [
        "src/nemik/__init__.py",
        "src/nemik/ratchetseries.py",
        "src/nemik/tracker.py",
    ],
    "readstrace": [
        "src/nemik/__init__.py",
        "src/nemik/readstrace.py",
    ],
    "rebaselines": [
        "src/nemik/__init__.py",
        "src/nemik/rebaselines.py",
    ],
    "retrobaseline": [
        "src/nemik/__init__.py",
        "src/nemik/retrobaseline.py",
    ],
    "retrolayers": [
        "src/nemik/__init__.py",
        "src/nemik/retrolayers.py",
    ],
    "retroreport": [
        "src/nemik/__init__.py",
        "src/nemik/retroingest.py",
        "src/nemik/retrolayers.py",
        "src/nemik/retroreport.py",
        "src/nemik/tomlview.py",
    ],
    "retrostub": [
        "src/nemik/__init__.py",
        "src/nemik/retrostub.py",
    ],
    "rewakeage": [
        "src/nemik/__init__.py",
        "src/nemik/clock.py",
        "src/nemik/rewakeage.py",
    ],
    "rmtree": [
        "src/nemik/__init__.py",
        "src/nemik/rmtree.py",
    ],
    "rolling": [
        "src/nemik/__init__.py",
        "src/nemik/rolling.py",
    ],
    "rolls": [
        "src/nemik/__init__.py",
        "src/nemik/rolls.py",
    ],
    "roundcli": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/hostroot.py",
        "src/nemik/landings.py",
        "src/nemik/roundcli.py",
        "src/nemik/roundfile.py",
        "src/nemik/roundof.py",
        "src/nemik/say.py",
    ],
    "rounddigest": [
        "src/nemik/__init__.py",
        "src/nemik/queuefiles.py",
        "src/nemik/rounddigest.py",
        "src/nemik/say.py",
    ],
    "roundfile": [
        "src/nemik/__init__.py",
        "src/nemik/roundfile.py",
    ],
    "roundgauges": [
        "src/nemik/__init__.py",
        "src/nemik/clock.py",
        "src/nemik/roundfile.py",
        "src/nemik/roundgauges.py",
        "src/nemik/roundof.py",
        "src/nemik/tracker.py",
    ],
    "roundof": [
        "src/nemik/__init__.py",
        "src/nemik/roundof.py",
    ],
    "ruler": [
        "src/nemik/__init__.py",
        "src/nemik/ruler.py",
    ],
    "say": [
        "src/nemik/__init__.py",
        "src/nemik/say.py",
    ],
    "schemagen": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/jsonarena.py",
        "src/nemik/jsonparse.py",
        "src/nemik/schemagen.py",
    ],
    "shapedepth": [
        "src/nemik/__init__.py",
        "src/nemik/shapedepth.py",
    ],
    "shellquote": [
        "src/nemik/__init__.py",
        "src/nemik/shellquote.py",
    ],
    "slotcolumn": [
        "src/nemik/__init__.py",
        "src/nemik/slotcolumn.py",
    ],
    "spawn": [
        "src/nemik/__init__.py",
        "src/nemik/shellquote.py",
        "src/nemik/spawn.py",
    ],
    "stale": [
        "src/nemik/__init__.py",
        "src/nemik/stale.py",
    ],
    "supports": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/cards.py",
        "src/nemik/supports.py",
    ],
    "tiers": [
        "src/nemik/__init__.py",
        "src/nemik/tiers.py",
    ],
    "tomlreader": [
        "src/nemik/__init__.py",
        "src/nemik/jsonarena.py",
        "src/nemik/tomlreader.py",
    ],
    "tracker": [
        "src/nemik/__init__.py",
        "src/nemik/tracker.py",
    ],
    "urnbase": [
        "src/nemik/__init__.py",
        "src/nemik/urnbase.py",
    ],
    "verify": [
        "src/nemik/__init__.py",
        "src/nemik/verify.py",
    ],
    "waitlog": [
        "src/nemik/__init__.py",
        "src/nemik/climate.py",
        "src/nemik/endpointurl.py",
        "src/nemik/hostroot.py",
        "src/nemik/otlpshapes.py",
        "src/nemik/otlpwire.py",
        "src/nemik/waitlog.py",
    ],
    "waitseries": [
        "src/nemik/__init__.py",
        "src/nemik/waitseries.py",
    ],
    "waitslo": [
        "src/nemik/__init__.py",
        "src/nemik/waitslo.py",
    ],
    "warrants": [
        "src/nemik/__init__.py",
        "src/nemik/rulingwords.py",
        "src/nemik/warrants.py",
    ],
    "wcagfacts": [
        "src/nemik/__init__.py",
        "src/nemik/wcagfacts.py",
    ],
    "weburl": [
        "src/nemik/__init__.py",
        "src/nemik/urnbase.py",
        "src/nemik/weburl.py",
    ],
    "where": [
        "src/nemik/__init__.py",
        "src/nemik/where.py",
    ],
    "withheld": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/jsonarena.py",
        "src/nemik/tracker.py",
        "src/nemik/urnbase.py",
        "src/nemik/withheld.py",
    ],
    "witnessreads": [
        "src/nemik/__init__.py",
        "src/nemik/witnessreads.py",
    ],
    "work": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/flags.py",
        "src/nemik/say.py",
        "src/nemik/shellquote.py",
        "src/nemik/spawn.py",
        "src/nemik/tracker.py",
        "src/nemik/work.py",
    ],
    "workmarks": [
        "src/nemik/__init__.py",
        "src/nemik/workmarks.py",
    ],
    "workrows": [
        "src/nemik/__init__.py",
        "src/nemik/workrows.py",
    ],
}
