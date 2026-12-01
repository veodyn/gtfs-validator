import com.univocity.parsers.common.TextParsingException;
import com.univocity.parsers.csv.CsvParser;
import java.io.BufferedReader;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.io.Reader;
import java.nio.charset.CharsetDecoder;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Paths;
import org.apache.commons.compress.archivers.zip.ZipArchiveEntry;
import org.apache.commons.compress.archivers.zip.ZipFile;
import org.apache.commons.io.ByteOrderMark;
import org.apache.commons.io.input.BOMInputStream;
import org.mobilitydata.gtfsvalidator.parsing.CsvFile;

public final class ZipEntryReads {
  private static final PrintStream OUT = System.out;

  public static void main(String[] args) throws Exception {
    String mode = args[0];
    if (mode.equals("digest")) {
      digestAll(args[1]);
      return;
    }
    try (ZipFile zip = ZipFile.builder().setPath(Paths.get(args[1])).get()) {
      ZipArchiveEntry entry = zip.getEntry(args[2]);
      InputStream raw;
      try {
        raw = zip.getInputStream(entry);
      } catch (Throwable failure) {
        OUT.println("OPEN " + describe(failure));
        return;
      }
      if (mode.equals("bytes")) {
        dumpBytes(raw);
      } else {
        schedule(raw, args.length > 3 ? Integer.parseInt(args[3]) : 4096);
      }
    }
  }

  private static String describe(Throwable failure) {
    return failure.getClass().getName() + ": " + failure.getMessage();
  }

  private static void digestAll(String path) throws Exception {
    try (ZipFile zip = ZipFile.builder().setPath(Paths.get(path)).get()) {
      for (ZipArchiveEntry entry : java.util.Collections.list(zip.getEntries())) {
        StringBuilder line = new StringBuilder(entry.getName()).append('\t');
        InputStream raw;
        try {
          raw = zip.getInputStream(entry);
        } catch (Throwable failure) {
          OUT.println(line.append("OPEN\t").append(describe(failure)));
          continue;
        }
        java.security.MessageDigest digest = java.security.MessageDigest.getInstance("SHA-256");
        byte[] buffer = new byte[8192];
        long total = 0;
        String status = "END";
        try {
          int count;
          while ((count = raw.read(buffer)) >= 0) {
            digest.update(buffer, 0, count);
            total += count;
          }
        } catch (Throwable failure) {
          status = "FAIL\t" + describe(failure);
        }
        StringBuilder hex = new StringBuilder();
        for (byte value : digest.digest()) {
          hex.append(String.format("%02x", value));
        }
        OUT.println(line.append(status).append('\t').append(total).append('\t').append(hex));
      }
    }
  }

  private static void dumpBytes(InputStream raw) throws IOException {
    OutputStream sink = System.out;
    byte[] buffer = new byte[8192];
    long total = 0;
    try {
      int count;
      while ((count = raw.read(buffer)) >= 0) {
        sink.write(buffer, 0, count);
        total += count;
      }
      sink.flush();
      System.err.println("END " + total);
    } catch (Throwable failure) {
      sink.flush();
      System.err.println("FAIL " + total + " " + describe(failure));
    }
  }

  private static void schedule(InputStream raw, int cap) {
    RecordingStream recorded = new RecordingStream(raw);
    BOMInputStream bom;
    try {
      bom = BOMInputStream.builder().setInputStream(recorded).setByteOrderMarks(ByteOrderMark.UTF_8).get();
    } catch (Throwable failure) {
      OUT.println("BOM " + describe(failure));
      return;
    }
    CharsetDecoder decoder =
        StandardCharsets.UTF_8.newDecoder().replaceWith("\uFFFD").onMalformedInput(CodingErrorAction.REPLACE);
    Reader reader = new RecordingReader(new BufferedReader(new InputStreamReader(bom, decoder)));
    var settings = CsvFile.createDefaultParserSettings();
    settings.setMaxCharsPerColumn(cap);
    CsvParser parser = new CsvParser(settings);
    long rows = 0;
    try {
      parser.beginParsing(reader);
      parser.getContext().headers();
      while (parser.parseNext() != null) {
        rows++;
      }
      OUT.println("DONE rows=" + rows);
    } catch (TextParsingException failure) {
      OUT.println("PARSE rows=" + rows + " line=" + failure.getLineIndex() + " column=" + failure.getColumnIndex()
          + " record=" + failure.getRecordNumber() + " char=" + failure.getCharIndex()
          + " content=" + failure.getParsedContent());
      OUT.println("MESSAGE " + failure.getMessage().replace("\n", "\\n").replace("\t", "\\t"));
    } catch (Throwable failure) {
      OUT.println("OTHER " + describe(failure));
    }
  }

  private static final class RecordingStream extends FilterInputStream {
    private long offset;

    RecordingStream(InputStream in) {
      super(in);
    }

    @Override
    public int read() throws IOException {
      try {
        int value = in.read();
        OUT.println("B1 at=" + offset + " -> " + value);
        if (value >= 0) {
          offset++;
        }
        return value;
      } catch (IOException | RuntimeException failure) {
        OUT.println("B1 at=" + offset + " !! " + describe(failure));
        throw failure;
      }
    }

    @Override
    public int read(byte[] bytes, int off, int len) throws IOException {
      try {
        int count = in.read(bytes, off, len);
        OUT.println("BN at=" + offset + " len=" + len + " -> " + count);
        if (count > 0) {
          offset += count;
        }
        return count;
      } catch (IOException | RuntimeException failure) {
        OUT.println("BN at=" + offset + " len=" + len + " !! " + describe(failure));
        throw failure;
      }
    }

    @Override
    public int available() throws IOException {
      int value = in.available();
      OUT.println("AV at=" + offset + " -> " + value);
      return value;
    }
  }

  private static final class RecordingReader extends Reader {
    private final Reader in;
    private long offset;

    RecordingReader(Reader in) {
      this.in = in;
    }

    @Override
    public int read(char[] buffer, int off, int len) throws IOException {
      try {
        int count = in.read(buffer, off, len);
        OUT.println("FILL at=" + offset + " len=" + len + " -> " + count);
        if (count > 0) {
          offset += count;
        }
        return count;
      } catch (IOException | RuntimeException failure) {
        OUT.println("FILL at=" + offset + " len=" + len + " !! " + describe(failure));
        throw failure;
      }
    }

    @Override
    public void close() throws IOException {
      in.close();
    }
  }
}
