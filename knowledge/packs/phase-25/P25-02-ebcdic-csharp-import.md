# P25-02 · Decode COBOL EBCDIC text in a C# importer

**Suggested agent IDs** 63, 27, 47

**Deliverable** C# importer byte-span fixture and deployment encoding verification record

## Quick guidance

Read COBOL EBCDIC character spans in a C# importer after selecting the source CCSID and verifying .NET encoding support. Preserve adjacent packed and binary fields byte for byte.

## Migration mapping

Read the dataset's declared coded character set identifier and the copybook offsets together. Register CodePagesEncodingProvider.Instance before requesting the equivalent .NET encoding. Require the exact code page to resolve on each deployment image and configure exception fallbacks. Isolate character spans before decoding. A single-byte codec may accept every byte, so validate known symbols against an independently produced sample.

## Worked example

A six-byte record contains a three-byte CP037 label, a two-byte unsigned binary count and a status. Decode C1 C2 40 as the padded label AB followed by one space. Read 00 80 separately as big-endian 128. Preserve the original status byte for its own field decoder.

## Acceptance check

Compare raw offsets, label length, punctuation and counts with a source export. Exercise a missing provider and a short record. Quarantine either before inserting anything. Reject substitution of the host's default encoding even when alphabetic samples pass.

## Reference

[Microsoft • Encoding.RegisterProvider](https://learn.microsoft.com/en-us/dotnet/api/system.text.encoding.registerprovider)
