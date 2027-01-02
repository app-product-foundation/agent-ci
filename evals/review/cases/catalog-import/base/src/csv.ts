/** Reads CSV (RFC 4180) and yields each data row as an object with the header names as keys. */
export declare function readCsv(file: NodeJS.ReadableStream): AsyncIterable<Record<string, string>>;
