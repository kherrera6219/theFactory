; 6502 checksum routine
        LDA #$00
        CLC
LOOP:   ADC $0200,X
        INX
        BNE LOOP
        STA $0300
        RTS
