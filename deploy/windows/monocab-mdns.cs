using System;
using System.Collections.Generic;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text;
using System.Threading;

internal static class Program
{
    const string MdnsName = "cargo.local";
    const string ShortName = "cargo";
    const int MdnsPort = 5353;
    const int LlmnrPort = 5355;
    static readonly string LogPath = @"C:\Users\MONOCAB_IPC\AppData\Local\monocab-mdns.log";
    static readonly object LogLock = new object();

    static void Main()
    {
        var mdns = new Thread(delegate () { Listen(MdnsName, MdnsPort, IPAddress.Parse("224.0.0.251"), true); });
        mdns.IsBackground = true;
        mdns.Start();
        Listen(ShortName, LlmnrPort, IPAddress.Parse("224.0.0.252"), false);
    }

    static void Listen(string hostName, int port, IPAddress group, bool mdns)
    {
        while (true)
        {
            Socket socket = null;
            try
            {
                var addresses = LanAddresses();
                Log(hostName + " addresses: " + string.Join(", ", addresses.ConvertAll(delegate (IPAddress a) { return a.ToString(); }).ToArray()));
                socket = Bind(addresses, port, group, hostName);
                Log("listening for " + hostName + " on UDP " + port);
                Serve(socket, addresses, hostName, port, group, mdns);
            }
            catch (Exception ex)
            {
                Log(hostName + " listener stopped: " + ex.GetType().Name + " " + ex.Message);
                if (socket != null)
                {
                    try { socket.Close(); } catch (Exception) { }
                }
                Thread.Sleep(10000);
            }
        }
    }

    static List<IPAddress> LanAddresses()
    {
        var found = new List<IPAddress>();
        foreach (var nic in NetworkInterface.GetAllNetworkInterfaces())
        {
            if (nic.OperationalStatus != OperationalStatus.Up)
            {
                continue;
            }
            foreach (var unicast in nic.GetIPProperties().UnicastAddresses)
            {
                if (unicast.Address.AddressFamily != AddressFamily.InterNetwork)
                {
                    continue;
                }
                var bytes = unicast.Address.GetAddressBytes();
                if (bytes[0] == 192 && bytes[1] == 168)
                {
                    found.Add(unicast.Address);
                }
            }
        }
        return found;
    }

    static Socket Bind(List<IPAddress> addresses, int port, IPAddress group, string hostName)
    {
        var socket = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp);
        socket.SetSocketOption(SocketOptionLevel.Socket, SocketOptionName.ReuseAddress, true);
        socket.SetSocketOption(SocketOptionLevel.IP, SocketOptionName.PacketInformation, true);
        socket.SetSocketOption(SocketOptionLevel.IP, SocketOptionName.MulticastTimeToLive, 255);
        socket.Bind(new IPEndPoint(IPAddress.Any, port));
        foreach (var address in addresses)
        {
            socket.SetSocketOption(
                SocketOptionLevel.IP,
                SocketOptionName.AddMembership,
                new MulticastOption(group, address));
            Log("joined " + hostName + " on " + address);
        }
        return socket;
    }

    static void Serve(Socket socket, List<IPAddress> addresses, string hostName, int port, IPAddress group, bool mdns)
    {
        var buffer = new byte[1500];
        while (true)
        {
            EndPoint remote = new IPEndPoint(IPAddress.Any, 0);
            var flags = SocketFlags.None;
            IPPacketInformation info;
            byte[] answer;
            int size = socket.ReceiveMessageFrom(buffer, 0, buffer.Length, ref flags, ref remote, out info);
            if (!TryAnswer(buffer, size, out answer, addresses, info.Address, (IPEndPoint)remote, hostName, port, mdns))
            {
                continue;
            }
            var who = (IPEndPoint)remote;
            if (mdns && who.Port == port)
            {
                socket.SendTo(answer, new IPEndPoint(group, port));
            }
            socket.SendTo(answer, who);
        }
    }

    static bool TryAnswer(byte[] query, int size, out byte[] answer, List<IPAddress> addresses, IPAddress arrivedOn, IPEndPoint who, string hostName, int port, bool mdns)
    {
        answer = null;
        if (size < 12 || (query[2] & 0x80) != 0)
        {
            return false;
        }
        int questions = (query[4] << 8) | query[5];
        if (questions < 1)
        {
            return false;
        }
        string name;
        int end = ReadName(query, size, 12, out name);
        if (end + 4 > size)
        {
            return false;
        }
        int type = (query[end] << 8) | query[end + 1];
        int klass = (query[end + 2] << 8) | query[end + 3];
        if (!name.Equals(hostName, StringComparison.OrdinalIgnoreCase) || (type != 1 && type != 255))
        {
            return false;
        }
        var ip = Choose(addresses, arrivedOn);
        if (ip == null)
        {
            return false;
        }
        bool multicastQuery = mdns && who.Port == port;
        byte[] encoded = Encode(hostName);
        if (multicastQuery)
        {
            answer = new byte[12 + encoded.Length + 10 + 4];
            answer[2] = 0x84;
            answer[7] = 1;
            Buffer.BlockCopy(encoded, 0, answer, 12, encoded.Length);
            WriteRecord(answer, 12 + encoded.Length, ip, true);
        }
        else
        {
            int questionLength = (end + 4) - 12;
            answer = new byte[12 + questionLength + 16];
            answer[0] = query[0];
            answer[1] = query[1];
            answer[2] = 0x84;
            answer[5] = 1;
            answer[7] = 1;
            Buffer.BlockCopy(query, 12, answer, 12, questionLength);
            answer[12 + questionLength] = 0xC0;
            answer[12 + questionLength + 1] = 0x0C;
            WriteRecord(answer, 12 + questionLength + 2, ip, mdns);
        }
        Log("answered " + hostName + " -> " + ip + " for " + who + " qu=" + ((klass & 0x8000) != 0));
        return true;
    }

    static void WriteRecord(byte[] packet, int at, IPAddress ip, bool flush)
    {
        packet[at + 1] = 1;
        packet[at + 2] = flush ? (byte)0x80 : (byte)0;
        packet[at + 3] = 1;
        packet[at + 7] = 120;
        packet[at + 9] = 4;
        Buffer.BlockCopy(ip.GetAddressBytes(), 0, packet, at + 10, 4);
    }

    static byte[] Encode(string host)
    {
        var parts = host.Split('.');
        int length = 1;
        foreach (var part in parts)
        {
            length += 1 + part.Length;
        }
        var bytes = new byte[length];
        int at = 0;
        foreach (var part in parts)
        {
            bytes[at++] = (byte)part.Length;
            Buffer.BlockCopy(Encoding.ASCII.GetBytes(part), 0, bytes, at, part.Length);
            at += part.Length;
        }
        return bytes;
    }

    static IPAddress Choose(List<IPAddress> addresses, IPAddress arrivedOn)
    {
        foreach (var address in addresses)
        {
            if (address.Equals(arrivedOn))
            {
                return address;
            }
        }
        if (addresses.Count == 1)
        {
            return addresses[0];
        }
        foreach (var address in addresses)
        {
            if (address.ToString().StartsWith("192.168.140.", StringComparison.Ordinal))
            {
                return address;
            }
        }
        return addresses.Count > 0 ? addresses[0] : null;
    }

    static int ReadName(byte[] buffer, int size, int offset, out string name)
    {
        var labels = new StringBuilder();
        int index = offset;
        int guard = 0;
        while (index < size && guard++ < 64)
        {
            int length = buffer[index];
            if (length == 0)
            {
                name = labels.ToString();
                return index + 1;
            }
            if ((length & 0xC0) == 0xC0)
            {
                name = labels.ToString();
                return index + 2;
            }
            index++;
            if (index + length > size)
            {
                break;
            }
            if (labels.Length > 0)
            {
                labels.Append('.');
            }
            labels.Append(Encoding.ASCII.GetString(buffer, index, length));
            index += length;
        }
        name = "";
        return size;
    }

    static void Log(string line)
    {
        var text = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + line + Environment.NewLine;
        lock (LogLock)
        {
            System.IO.File.AppendAllText(LogPath, text);
        }
    }
}
