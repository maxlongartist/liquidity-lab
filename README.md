# Concentrated liquidity lab

Two independent implementations of liquidity management, extracted from a Robinhood Chain LP agent and a Solana DLMM simulator.

| Model | Boundary to inspect | Run locally |
| --- | --- | --- |
| [Uniswap v3 math](math_v3.py) | Crossing a price boundary leaves the position in one asset. The [round-trip tests](test_math.py) recover liquidity from token amounts on either side. | `python3 -m unittest -v` |
| [DLMM policy](strategy.js) | Both endpoint bins are inside the range. The [decision tests](strategy.test.js) check width limits and the priority of a downside exit over repositioning. | `node --test strategy.test.js` |

Use Python 3.12 and Node.js 22. No dependency installation or wallet is needed. The Python model uses floating-point approximations. The JavaScript module returns proposed actions for supplied state. Neither includes transaction construction or execution.
