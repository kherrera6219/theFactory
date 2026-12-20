**FREE
DCL-S total PACKED(9:2) INZ(0);
DCL-DS orderRec QUALIFIED;
  orderId CHAR(10);
  amount PACKED(7:2);
END-DS;
BEGSR calcTotal;
  total = total + orderRec.amount;
ENDSR;
*INLR = *ON;
