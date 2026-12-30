# DPIA-2025-03: Instant credit scoring (fictional)

Data protection impact assessment · System: CS-CREDIT · Approved by the Group DPO on 14 March 2025

## 1. The processing

The instant credit scoring model uses the applicant's wallet transaction history, income declared in the application, repayment history on earlier Contoso Pay loans and identity details to score small-loan applications. The score decides whether the loan is approved and sets the credit limit. The lawful basis is that the processing is necessary to enter into the loan contract the customer applies for.

## 2. Necessity and proportionality

Only data needed to assess affordability and repayment risk is used. Data on gender, age and location is not used as an input to the model. The model is retrained every six months on the last 24 months of loan data.

## 3. Risks to people

The main risks are unfair outcomes for groups of customers, wrong decisions caused by errors in the data, and customers not understanding why they were declined.

## 4. Measures

Outcomes are tested for differences by gender and age before each release and every quarter. Declined applicants receive the main reasons for the decline in the app. Applications under EUR 500 are decided without human involvement; a customer who disagrees can complain through customer support, and complaints are answered within 14 days.

## 5. Conclusion

With these measures, the residual risk is acceptable. The DPIA is reviewed every year and whenever the model changes materially.
