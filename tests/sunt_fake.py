"""가상 sunt SAT 화면 스트림 (2026-12-10 사내 CM 로그의 제어 문자 구조를 흉내, 데이터는 가상)."""

from pbx_ops.collect.transport import Channel

ESC = "\x1b"
FKEYS = f"{ESC}7{ESC}[25;1H{ESC}[0;7mF1=Cancel F2=Refresh F3=Submit F4=Clr Fld F5=Help F6=Update F7=Nxt Pg F8=Prv Pg {ESC}[0m{ESC}8"
CLEAR_BODY = f"{ESC}[2;1H" + f"{ESC}[K{ESC}[B" * 21
PROMPT = f"{ESC}[24;1H{ESC}[KCommand: "
GREETING = ("Last login: Wed Dec  9 18:20:33 MST 2026 from 192.0.2.100 on web\r\n"
            f"{ESC}c{ESC}[1;24r{ESC}[1;1H{ESC}[0J\r\n\r\rPin:         \r\n\r\r"
            "System: Large                        Software Version: R020x.02.0.229.0\r\n\r\r"
            "Terminal Type (513, 715, 4410, 4425, VT220, NTT, W2KTT, SUNT): [513] ")
AFTER_SUNT = (f"sunt{CLEAR_BODY}{ESC}[2J{ESC}[2;22r{ESC}<{ESC}[21;3|{ESC}SB{ESC}[?99h{FKEYS}"
              f"{ESC}[1;0H\r\nThis system is restricted to authorized users.\r\n{PROMPT}")

STATIONS = [  # (ext, port, name, type, room)  가상 데이터
    ("5001", "001V406", "", "CallrID", ""),
    ("5003", "X", "test", "CallrID", ""),
    ("5005", "S000007", "User 01", "9611", "9001"),
    ("5006", "S000008", "User 02", "9641", "9002"),
    ("5007", "S000045", "User 03", "9641", "9003"),
    ("5008", "001V405", "User 04", "2500", ""),
    ("5009", "S000009", "User 05", "9641", "9004"),
    ("5010", "S000010", "User 06", "9640", "9005"),
]


def station_page(rows, page, last):
    out = [CLEAR_BODY, f"{ESC}7{ESC}[1;1H{ESC}[0;7mlist station {ESC}[0m{ESC}8",
           f"{ESC}7{ESC}[1;65H{ESC}[0;7m       Page   {page}{ESC}[0m{ESC}8",
           f"{ESC}[3;1H{ESC}[3;35HSTATIONS\r\n\r\n",
           f"{ESC}[5;1HExt/          Port/   Name/                          Room/      Cv1/  COR/\r\n",
           f"{ESC}[6;1H Hunt-to       Type      Surv GK NN      Move  Cable   Jack   Cv2  COS  TN\r\n\r\n"]
    r = 8
    for ext, port, name, typ, room in rows:
        out.append(f"{ESC}[{r};1H{ext:<16}{ESC}[{r};18H{port:<7}{ESC}[{r};26H{name:<27}{ESC}[{r};54H{'':10}"
                   f"{ESC}[{r};66H{room:<4}{ESC}[{r};71H1   \r\n")
        out.append(f"{ESC}[{r + 1};1H{'':16}{ESC}[{r + 1};18H{typ:<9}{ESC}[{r + 1};28H{'':15}{ESC}[{r + 1};44Hno    "
                   f"{ESC}[{r + 1};70H1 {ESC}[{r + 1};73H1  \r\n")
        r += 2
    msg = "Command successfully completed" if last else "\t\tpress CANCEL to quit --  press NEXT PAGE to continue"
    out.append(f"{ESC}7{ESC}[23;0H{ESC}[0;7m{'':80}{ESC}[0m{ESC}[23;0H{ESC}[0;7m{msg}{ESC}[0m{ESC}8{FKEYS}")
    if last:
        out.append(f"{ESC}7{ESC}[1;65H{ESC}[0;7m{'':16}{ESC}[0m{ESC}8{PROMPT}{CLEAR_BODY}")
    return "".join(out)


class FakeSunt:
    """명령별 응답 상태기계. feed(보낸 문자열) → 돌려줄 문자열."""

    NEXT = f"{ESC}[18~"
    CANCEL = f"{ESC}[11~"
    SUBMIT = f"{ESC}[13~"
    in_form = False  # display alarms 조건 입력 화면 (2026-12-28 사내 CM 화면 구조)
    submit_works = cancel_works = True

    def __init__(self, per_page=7, stations=STATIONS, pin=None):
        self.pin = pin  # 정하면 터미널 타입 질문 전에 PIN 을 묻는다
        self.per_page = per_page
        self.stations = stations
        self.pages = []
        self.closed = False
        self.sent = []

    def greeting(self):
        return GREETING[:GREETING.index("Pin:")] + "Pin: " if self.pin else GREETING

    def feed(self, data):
        self.sent.append(data)
        if self.pin and not self.pages and data == self.pin + "\r" and self.sent == [data]:
            return "         \r\n\r\r" + GREETING[GREETING.index("System:"):]
        if self.pin and self.sent == [data]:
            return "\r\nLogin incorrect\r\nPin: "
        if data == "sunt\r":
            return AFTER_SUNT
        if self.in_form:
            return self._form(data)
        if data == "display alarms\r":
            self.in_form = True
            return data[:-1] + FORM
        if data == self.NEXT and self.pages:
            return self.pages.pop(0)
        if data == self.CANCEL:
            self.pages = []
            return f"{ESC}7{ESC}[23;0H{ESC}[0;7mCommand canceled{ESC}[0m{ESC}8{PROMPT}{CLEAR_BODY}"
        if data == "logoff\r":
            return f"logoff{CLEAR_BODY}\r\n\tProceed With Logoff: [n] "
        if data == "y\r":
            self.closed = True
            return "y"
        cmd = data.rstrip("\r")
        if cmd == "list station":
            chunks = [self.stations[i:i + self.per_page] for i in range(0, len(self.stations), self.per_page)]
            pages = [station_page(c, i + 1, i == len(chunks) - 1) for i, c in enumerate(chunks)]
            self.pages = pages[1:]
            return cmd + pages[0]
        return (f"{cmd}{ESC}7{ESC}[23;0H{ESC}[0;7m\"{cmd.split()[0]}\" is an invalid entry; please press HELP"
                f"{ESC}[0m{ESC}8{PROMPT}")


    def _form(self, data):
        if data == self.CANCEL and self.cancel_works:
            self.in_form = False
            return f"{ESC}7{ESC}[23;0H{ESC}[0;7mCommand canceled{ESC}[0m{ESC}8{PROMPT}{CLEAR_BODY}"
        if data == self.SUBMIT and self.submit_works:
            self.in_form = False
            return (CLEAR_BODY + f"{ESC}[3;34HALARM REPORT{ESC}[5;1HPort      Mtce      On   Alt           Alarm   Svc   Ack? Date        Date"
                    f"{ESC}[6;11HName      Brd? Name          Type    State 1 2  Alarmed     Resolved"
                    f"{ESC}[8;1HS000051   DIG-IP-S  n 5016             WARNING  OUT      12/06/16:02 00/00/00:00"
                    f"{ESC}7{ESC}[23;0H{ESC}[0;7mCommand successfully completed{ESC}[0m{ESC}8{PROMPT}")
        if data in (self.CANCEL, self.SUBMIT):
            return ""
        return (f"{ESC}7{ESC}[23;0H{ESC}[0;7m\"{data[0]}\" is an invalid entry; please press HELP{ESC}[0m{ESC}8"
                f"{ESC}[7;20HActive? ")


FORM = (f"{CLEAR_BODY}{ESC}[3;7HThe following options control which alarms will be displayed.{ESC}[4;9HALARM TYPES"
        f"{ESC}[7;20HActive? {ESC}[7;28H{ESC}[0;4my{ESC}[0m{ESC}[20;29HCategory: {ESC}[20;39H{ESC}[0;4m         {ESC}[0m"
        f"{ESC}[22;15HTrunk ( group/member ): {ESC}[22;39H{ESC}[0;4m    {ESC}[0m{ESC}[7;28H")


class FakeSuntChannel(Channel):
    def __init__(self, fake=None):
        super().__init__()
        self.fake = fake or FakeSunt()
        self._pending = self.fake.greeting()

    def _send(self, data):
        self._pending += self.fake.feed(data)

    def _recv(self, wait):
        out, self._pending = self._pending, ""
        return out
