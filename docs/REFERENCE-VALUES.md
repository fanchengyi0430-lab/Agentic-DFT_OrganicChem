# Literature values beside the computed ones

Each worked example answers a question in the gas phase at 298.15 K and 1 atm with M06-2X/6-311+G(d,p)//M06-2X/6-31G(d), or its unrestricted form for the radical. This page puts published values beside the computed ones.

Read it as context. No literature value was used to choose a structure, a setting or a check, and agreement here is not a validation of the method. Most measurements were made at another temperature or in solution, and several rows compare quantities that are related but not the same; each table says so.

How each literature value was checked, on 11 December 2026:

- **A**: read in the cited paper or its preprint.
- **B**: read in an excerpt or a secondary source, not in the paper itself.
- **C**: only the bibliographic record of the citation was confirmed.

Every citation on this page was matched to its Crossref record. Energies are in kcal/mol.

## Claisen rearrangement

[Example page](../examples/ts-pilot/README.md). Allyl vinyl ether to 4-pentenal.

| Quantity | Computed here | Literature | Check |
|---|---:|---|---|
| Activation enthalpy | ΔH‡ 31.4 from the lowest reactant shape found; 29.2 from the shape the reaction path ends at (298.15 K) | Activation energy 30.6, entropy of activation −7.7 cal mol⁻¹ K⁻¹ at 180 °C, gas phase, first order (Schuler and Murphy) | B |

The measured activation energy corresponds to ΔH‡ of about 29.7 at 180 °C (activation energy minus RT; this page's arithmetic). The computed values are for 298.15 K.

- F. W. Schuler and G. W. Murphy, *J. Am. Chem. Soc.* **1950**, *72*, 3155–3159. [doi:10.1021/ja01163a096](https://doi.org/10.1021/ja01163a096)
- R. L. Vance, N. G. Rondan, K. N. Houk, F. Jensen, W. T. Borden, A. Komornicki and E. Wimmer, *J. Am. Chem. Soc.* **1988**, *110*, 2314–2315 (chair and boat transition structures; check C). [doi:10.1021/ja00215a059](https://doi.org/10.1021/ja00215a059)
- L. Claisen, *Ber. Dtsch. Chem. Ges.* **1912**, *45*, 3157–3166 (the reaction; check C). [doi:10.1002/cber.19120450348](https://doi.org/10.1002/cber.19120450348)

## Butadiene and ethylene

[Example page](../examples/diels-alder/README.md). Diels–Alder reaction to cyclohexene, from the separated reactants.

| Quantity | Computed here | Literature | Check |
|---|---:|---|---|
| Activation enthalpy | ΔH‡ 20.77 at 298.15 K (ΔE‡ 19.64) | Activation energy 27.5 ± 0.5, gas phase, 760–921 K; evaluated ΔH‡ at 0 K 23.3 ± 2 | A |
| Reaction enthalpy | ΔH −43.13 at 298.15 K | −39.6 ± 1, average of four determinations | A |

The literature values are from Table 1 of Guner et al., who evaluated the measurements and converted the activation energy of Rowley and Steiner to 0 K. The computed ΔH‡ is 2.5 below the evaluated value, whose stated uncertainty is 2, and the computed reaction is more exothermic than the measured average by 3.5. The computed values are at 298.15 K and the evaluated barrier is at 0 K.

- V. Guner, K. S. Khuong, A. G. Leach, P. S. Lee, M. D. Bartberger and K. N. Houk, *J. Phys. Chem. A* **2003**, *107*, 11445–11459. [doi:10.1021/jp035501w](https://doi.org/10.1021/jp035501w)
- D. Rowley and H. Steiner, *Discuss. Faraday Soc.* **1951**, *10*, 198 (the measurement; check C). [doi:10.1039/DF9511000198](https://doi.org/10.1039/DF9511000198)
- K. N. Houk, Y.-T. Lin and F. K. Brown, *J. Am. Chem. Soc.* **1986**, *108*, 554–556 (the concerted transition state; check C). [doi:10.1021/ja00263a059](https://doi.org/10.1021/ja00263a059)

## 5-Hexenyl ring closure

[Example page](../examples/radical-closure/README.md). 5-exo closure of the 5-hexenyl radical to the cyclopentylmethyl radical.

| Quantity | Computed here | Literature | Check |
|---|---:|---|---|
| Free-energy barrier | ΔG‡ 11.92 harmonic, 11.03 quasi-harmonic, from the lowest chain shape found (gas phase) | Rate constant about 2 × 10⁵ s⁻¹ at 25 °C in solution | B |

That rate constant corresponds to ΔG‡ of about 10.2 by the Eyring equation with a transmission coefficient of 1 (this page's arithmetic). The measurement is in solution and the calculation is in the gas phase.

- C. Chatgilialoglu, K. U. Ingold and J. C. Scaiano, *J. Am. Chem. Soc.* **1981**, *103*, 7739–7742. [doi:10.1021/ja00416a008](https://doi.org/10.1021/ja00416a008)

## Chloride and bromomethane

[Example page](../examples/ion-pair/README.md). The example's question is the substitution when chloride arrives as its tetramethylammonium ion pair in the gas phase. No measurement of that system was found. The free-anion reaction, which the example reports as a side row, has a benchmark.

| Quantity | Computed here | Literature | Check |
|---|---:|---|---|
| Cl⁻ + CH₃Br → Br⁻ + CH₃Cl, reaction energy | ΔG −8.35 at 298.15 K | Electronic energy, without zero-point energy: −8.56 by the W1′ method; −6.86 from experiment put on the same footing | A |

The two columns are different quantities: the example page gives a free energy and the benchmark an electronic energy. The benchmark's authors write that the experimental value for this reaction may need to be reconsidered. The barrier of the free-anion reaction is not computed in the example.

- S. Parthiban, G. de Oliveira and J. M. L. Martin, *J. Phys. Chem. A* **2001**, *105*, 895–904. [doi:10.1021/jp0031000](https://doi.org/10.1021/jp0031000); read as the preprint [arXiv physics/0011029](https://arxiv.org/abs/physics/0011029).
- D. Cook and A. J. Parker, *J. Chem. Soc. B* **1968**, 142 (halide exchange in dimethylformamide, another cation in a polar solvent; no number from it is used; check C). [doi:10.1039/J29680000142](https://doi.org/10.1039/J29680000142)

## Cyclopentadiene and maleic anhydride

[Example page](../examples/endo-exo/README.md). Endo and exo Diels–Alder additions.

| Quantity | Computed here | Literature | Check |
|---|---:|---|---|
| Which transition state is lower | Endo, by 2.00 in free energy | The endo adduct is the main product of the reaction | C |
| Which adduct is more stable | Exo, by 0.32 in free energy | No value was checked for this page | |

No measured barrier for this reaction was confirmed in a source that could be read for this page. The kinetic study usually cited is J. Sauer, H. Wiest and A. Mielert, *Chem. Ber.* **1964**, *97*, 3183 (rate constants of cyclopentadiene with dienophiles in dioxane); neither that citation nor a number from it was checked.

- K. Alder and G. Stein, *Angew. Chem.* **1937**, *50*, 510–519 (the endo rule). [doi:10.1002/ange.19370502804](https://doi.org/10.1002/ange.19370502804)

## Method references

- M06-2X: Y. Zhao and D. G. Truhlar, *Theor. Chem. Acc.* **2008**, *120*, 215–241. [doi:10.1007/s00214-007-0310-x](https://doi.org/10.1007/s00214-007-0310-x)
- Quasi-harmonic free energies: S. Grimme, *Chem. Eur. J.* **2012**, *18*, 9955–9964. [doi:10.1002/chem.201200497](https://doi.org/10.1002/chem.201200497)
