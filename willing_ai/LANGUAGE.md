# Språkforståelse: encoder_v1 → kandidat encoder_v2

Den gamle notebooken viser 97,4 % på det tilfeldig delte testsettet,
men 26,7 % på de 15 håndskrevne utfordringsspørsmålene. Disse tallene
er lagrede notebook-resultater, ikke en ny kjørt måling.

## Uavhengig benchmark

`data/language_benchmark.json` inneholder 110 nye, håndskrevne spørsmål:
ti per kjent intensjon og tjue for ukjente eller nektende spørsmål.
Testsettet ble kontrollert mot normaliserte setninger fra den originale
notebooken og treningsfilen; ingen eksakte token-duplikater ble funnet.
Det må ikke legges inn i treningsdata. Hvis det brukes til gjentatt
modellvalg, må et nytt uavhengig testsett lages før produksjonssetting.

Fra repo-roten, med et Python-miljø som har NumPy og ONNX Runtime:

```bash
python -m willing_ai.evaluate_language --report baseline_v1.json
```

Benchmarken evaluerer encoderens rå klassifisering og den eksisterende
0,7-grensen for å avstå fra svar. Den måler per-intent-treff,
ukjente ord, avvisning av unknown, feil med høy confidence og dekning.
Den måler ikke dekoderen, Flask eller om et gitt svar fra sensordata
er semantisk korrekt. Til det trengs separate runtime-tester.

Uten ONNX Runtime kan orddekning og token-kollisjoner kontrolleres:

```bash
python -m willing_ai.evaluate_language --check-only
```

## Tren en kandidat på utviklings-PC-en

Den opprinnelige filen `willing_training_v2.json` er nødvendig.
Den ligger ikke i GitHub. Oppgi lokal filsti til din egen kopi.
Scriptet leser også de opprinnelige håndskrevne eksemplene fra notebooken.

```bash
python -m pip install torch numpy onnx onnxruntime
python -m willing_ai.train_encoder_v2 --legacy-data "willing_training_v2.json"
```

Det nye datasettet legger til naturligere formuleringer og vanskelige
unknown-eksempler, inkludert negasjoner og spørsmål om utstyr som ikke
er støttet. En del av dem holdes utenfor treningen som naturlig
validering. Det gamle template-datasettet inngår fortsatt i treningen,
men ikke i denne nye valideringen. Nye naturlige treningsspørsmål vektes
opp. Eksakte token-duplikater på tvers av trenings-/evalueringssett
filtreres; nær-parafraser kan fortsatt forekomme.

Modellen bruker samme arkitektur som encoder_v1, men nytt vocabulary,
word dropout, label smoothing og early stopping på vanlig
cross-entropy fra naturlig valideringsdata. De opprinnelige ti
intent-ID-ene bevares. Ingen ny utgangsklasse for kontroll av utstyr.
Unknown og lav confidence skal fortsatt føre til at AI-en avstår.

Kandidaten lagres som `willing_ai/models/encoder_v2.pt`, `.onnx` og `.json`.
Eksporten kjører samme PyTorch/ONNX-paritetstest som tidligere.
Runtime og encoder_v1 blir ikke erstattet.

Etter trening:

```bash
python -m willing_ai.evaluate_language --model willing_ai/models/encoder_v2.onnx --metadata willing_ai/models/encoder_v2.json --report candidate_v2.json
```

Sammenlign baseline og kandidat, særlig høy-confidence-feil og avvisning
av ukjente spørsmål; høy dekningsgrad alene er ikke tilstrekkelig.
Før eventuell aktivering må kandidatinferens på PC og Pi verifiseres
og deknings-/feilratene vurderes opp mot nye uavhengige spørsmål.
En klassifiseringsmodell er ikke en sikkerhetsmekanisme for fysisk styring.

## Tester

```bash
python -m unittest willing_ai.test_language -v
```

Testene bruker standardbiblioteket og encoderens eksisterende JSON
metadata. De validerer datasplitt, tokenisering, avvisningsmetrikker
og at benchmark og tilleggstrening ikke har eksakte duplikater.
