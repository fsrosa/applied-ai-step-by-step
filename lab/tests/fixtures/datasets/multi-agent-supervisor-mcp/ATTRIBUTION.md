# MultiWOZ 2.1 subset

Four test goals (`SNG01884`, `SNG1066`, `MUL1598`, `PMUL2859`) and the database rows they need,
from MultiWOZ 2.1 (`data/MultiWOZ_2.1.zip`) at commit
`fe0c8e65cfcd8462bd33c86e35f21addc84ca82b` of https://github.com/budzianowski/multiwoz.

- `goals.json`: the `goal` object of each dialogue, unchanged, plus the four test ids.
- `db.json`: the restaurant, hotel and attraction tables without the `introduction` and
  `location` fields, and the Tuesday trains between Bishops Stortford and Cambridge.

License: MIT, Copyright (c) 2019 Paweł Budzianowski.
