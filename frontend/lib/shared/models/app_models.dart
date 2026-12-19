class PropertyItem {
  final int? ownerId;
  final int id;
  final String code;
  final String name;
  /// Địa chỉ chi tiết (số nhà, tên đường) = trường `address` của Property Service. Là trường được ghi.
  final String address;
  final String district;
  final String ward;
  final String city;
  /// Địa chỉ đã ghép (`full_address`, chỉ đọc) = address, ward, district, city. Chỉ dùng để hiển thị,
  /// không bao giờ gửi ngược lên backend.
  final String fullAddress;
  final int totalRooms;
  final int occupiedRooms;
  final int availableRooms;
  final int maintenanceRooms;
  final String status; // ACTIVE, INACTIVE
  final String description;

  const PropertyItem({
    this.ownerId,
    required this.id,
    required this.code,
    required this.name,
    required this.address,
    required this.district,
    this.ward = '',
    this.city = '',
    this.fullAddress = '',
    required this.totalRooms,
    required this.occupiedRooms,
    required this.availableRooms,
    this.maintenanceRooms = 0,
    required this.status,
    this.description = '',
  });

  /// Địa chỉ để hiển thị: địa chỉ đầy đủ do backend ghép, nếu không có thì dùng địa chỉ chi tiết.
  String get displayAddress => fullAddress.isNotEmpty ? fullAddress : address;

  PropertyItem copyWith({
    String? code,
    String? name,
    String? address,
    String? district,
    String? ward,
    String? city,
    String? fullAddress,
    int? totalRooms,
    int? occupiedRooms,
    int? availableRooms,
    int? maintenanceRooms,
    String? status,
    String? description,
  }) {
    return PropertyItem(
      ownerId: ownerId,
      id: id,
      code: code ?? this.code,
      name: name ?? this.name,
      address: address ?? this.address,
      district: district ?? this.district,
      ward: ward ?? this.ward,
      city: city ?? this.city,
      fullAddress: fullAddress ?? this.fullAddress,
      totalRooms: totalRooms ?? this.totalRooms,
      occupiedRooms: occupiedRooms ?? this.occupiedRooms,
      availableRooms: availableRooms ?? this.availableRooms,
      maintenanceRooms: maintenanceRooms ?? this.maintenanceRooms,
      status: status ?? this.status,
      description: description ?? this.description,
    );
  }
}

class RoomItem {
  final int id;
  final String code;
  final String name;
  final int propertyId;
  final String propertyName;
  final int floor;
  final double rentPrice;
  final double area;
  final int currentOccupants;
  final int maxOccupants;
  final String status; // AVAILABLE, OCCUPIED, FULL, RESERVED, MAINTENANCE, INACTIVE
  final String description;
  final bool isRentable;
  final String rentabilityReason;

  const RoomItem({
    required this.id,
    required this.code,
    required this.name,
    required this.propertyId,
    required this.propertyName,
    this.floor = 1,
    required this.rentPrice,
    required this.area,
    required this.currentOccupants,
    required this.maxOccupants,
    required this.status,
    this.description = '',
    this.isRentable = true,
    this.rentabilityReason = '',
  });

  RoomItem copyWith({
    String? code,
    String? name,
    int? propertyId,
    String? propertyName,
    int? floor,
    double? rentPrice,
    double? area,
    int? currentOccupants,
    int? maxOccupants,
    String? status,
    String? description,
    bool? isRentable,
    String? rentabilityReason,
  }) {
    return RoomItem(
      id: id,
      code: code ?? this.code,
      name: name ?? this.name,
      propertyId: propertyId ?? this.propertyId,
      propertyName: propertyName ?? this.propertyName,
      floor: floor ?? this.floor,
      rentPrice: rentPrice ?? this.rentPrice,
      area: area ?? this.area,
      currentOccupants: currentOccupants ?? this.currentOccupants,
      maxOccupants: maxOccupants ?? this.maxOccupants,
      status: status ?? this.status,
      description: description ?? this.description,
      isRentable: isRentable ?? this.isRentable,
      rentabilityReason: rentabilityReason ?? this.rentabilityReason,
    );
  }
}

class TenantItem {
  final int id;
  final int? roomId;

  /// Tài khoản đăng nhập (Identity user id, vai trò TENANT) gắn với hồ sơ; null = chưa liên kết.
  final int? userId;

  /// Chủ trọ sở hữu hồ sơ (do backend gán từ JWT, chỉ đọc).
  final int? landlordId;
  final String fullName;
  final String phone;
  final String email;
  final String idCard;
  final String currentRoom;
  final String propertyName;
  final String startDate;
  final String status; // ACTIVE, INACTIVE, MOVED_OUT (Tenant Service)
  final String permanentAddress;
  final String birthDate;
  final String gender;
  final String occupation;
  final String emergencyContactName;
  final String emergencyContactPhone;
  final bool temporaryResidenceRegistered;
  final String notes;

  const TenantItem({
    required this.id,
    this.roomId,
    this.userId,
    this.landlordId,
    required this.fullName,
    required this.phone,
    required this.email,
    this.idCard = '',
    required this.currentRoom,
    required this.propertyName,
    required this.startDate,
    required this.status,
    this.permanentAddress = '',
    this.birthDate = '',
    this.gender = '',
    this.occupation = '',
    this.emergencyContactName = '',
    this.emergencyContactPhone = '',
    this.temporaryResidenceRegistered = false,
    this.notes = '',
  });

  TenantItem copyWith({
    int? roomId,
    int? userId,
    String? fullName,
    String? phone,
    String? email,
    String? idCard,
    String? currentRoom,
    String? propertyName,
    String? startDate,
    String? status,
    String? permanentAddress,
    String? birthDate,
    String? gender,
    String? occupation,
    String? emergencyContactName,
    String? emergencyContactPhone,
    bool? temporaryResidenceRegistered,
    String? notes,
  }) {
    return TenantItem(
      id: id,
      roomId: roomId ?? this.roomId,
      userId: userId ?? this.userId,
      landlordId: landlordId,
      fullName: fullName ?? this.fullName,
      phone: phone ?? this.phone,
      email: email ?? this.email,
      idCard: idCard ?? this.idCard,
      currentRoom: currentRoom ?? this.currentRoom,
      propertyName: propertyName ?? this.propertyName,
      startDate: startDate ?? this.startDate,
      status: status ?? this.status,
      permanentAddress: permanentAddress ?? this.permanentAddress,
      birthDate: birthDate ?? this.birthDate,
      gender: gender ?? this.gender,
      occupation: occupation ?? this.occupation,
      emergencyContactName: emergencyContactName ?? this.emergencyContactName,
      emergencyContactPhone: emergencyContactPhone ?? this.emergencyContactPhone,
      temporaryResidenceRegistered:
          temporaryResidenceRegistered ?? this.temporaryResidenceRegistered,
      notes: notes ?? this.notes,
    );
  }
}

class TenantHistoryItem {
  final int id;
  final int? roomId;
  final int? contractId;
  final String moveInDate;
  final String moveOutDate;
  final String note;

  const TenantHistoryItem({
    required this.id,
    this.roomId,
    this.contractId,
    required this.moveInDate,
    this.moveOutDate = '',
    this.note = '',
  });
}

class ContractItem {
  final int id;
  final int? roomId;
  final int? tenantId;
  final String code;
  final String tenantName;
  final String roomName;
  final String propertyName;
  final String startDate;
  final String endDate;
  final double rentPrice;
  final double depositAmount;
  final int billingDayOfMonth;
  final String status; // DRAFT, ACTIVE, EXTENDED, TERMINATING, TERMINATED (EXPIRING/OVERDUE chỉ là trạng thái hiển thị)
  final String termsAndConditions;
  final String terminatedAt;
  final String terminationReason;

  // --- Theo dõi hạn (backend tính; hợp đồng quá hạn vẫn ACTIVE, chỉ bị đánh dấu — BR-18) ---
  final int? daysRemaining;
  final bool isOverdue;
  final int overdueDays;

  /// OVERDUE / EXPIRING_SOON / OK; rỗng khi hợp đồng không còn chạy.
  final String expiryState;

  // --- Giá & tiền cọc ---
  final double currentRent; // giá đang áp dụng hôm nay (rentPrice = giá mới nhất theo hợp đồng)
  final double depositReceived;
  final double depositBalance;

  /// NONE / UNPAID / PARTIAL / HELD / SETTLED
  final String depositStatus;
  final List<ContractTermItem> terms;

  // --- Kết quả quyết toán ---
  final double settlementRefund;
  final double settlementExtraDue;
  final bool endedWithDebt;

  const ContractItem({
    required this.id,
    this.roomId,
    this.tenantId,
    required this.code,
    required this.tenantName,
    required this.roomName,
    required this.propertyName,
    required this.startDate,
    required this.endDate,
    required this.rentPrice,
    required this.depositAmount,
    this.billingDayOfMonth = 5,
    required this.status,
    this.termsAndConditions = '',
    this.terminatedAt = '',
    this.terminationReason = '',
    this.daysRemaining,
    this.isOverdue = false,
    this.overdueDays = 0,
    this.expiryState = '',
    this.currentRent = 0,
    this.depositReceived = 0,
    this.depositBalance = 0,
    this.depositStatus = '',
    this.terms = const <ContractTermItem>[],
    this.settlementRefund = 0,
    this.settlementExtraDue = 0,
    this.endedWithDebt = false,
  });

  /// Hợp đồng đang chạy (còn hiệu lực dù có thể đã quá hạn).
  bool get isRunning => status == 'ACTIVE' || status == 'EXTENDED';

  /// Trạng thái hiển thị: hợp đồng đang chạy được tách thành OVERDUE (quá hạn) / EXPIRING (sắp hết hạn).
  String get displayStatus {
    if (!isRunning) return status;
    if (isOverdue) return 'OVERDUE';
    if (expiryState == 'EXPIRING_SOON') return 'EXPIRING';
    return status;
  }

  ContractItem copyWith({
    int? roomId,
    int? tenantId,
    String? code,
    String? tenantName,
    String? roomName,
    String? propertyName,
    String? startDate,
    String? endDate,
    double? rentPrice,
    double? depositAmount,
    int? billingDayOfMonth,
    String? status,
    String? termsAndConditions,
    String? terminatedAt,
    String? terminationReason,
  }) {
    return ContractItem(
      id: id,
      roomId: roomId ?? this.roomId,
      tenantId: tenantId ?? this.tenantId,
      code: code ?? this.code,
      tenantName: tenantName ?? this.tenantName,
      roomName: roomName ?? this.roomName,
      propertyName: propertyName ?? this.propertyName,
      startDate: startDate ?? this.startDate,
      endDate: endDate ?? this.endDate,
      rentPrice: rentPrice ?? this.rentPrice,
      depositAmount: depositAmount ?? this.depositAmount,
      billingDayOfMonth: billingDayOfMonth ?? this.billingDayOfMonth,
      status: status ?? this.status,
      termsAndConditions: termsAndConditions ?? this.termsAndConditions,
      terminatedAt: terminatedAt ?? this.terminatedAt,
      terminationReason: terminationReason ?? this.terminationReason,
      daysRemaining: daysRemaining,
      isOverdue: isOverdue,
      overdueDays: overdueDays,
      expiryState: expiryState,
      currentRent: currentRent,
      depositReceived: depositReceived,
      depositBalance: depositBalance,
      depositStatus: depositStatus,
      terms: terms,
      settlementRefund: settlementRefund,
      settlementExtraDue: settlementExtraDue,
      endedWithDebt: endedWithDebt,
    );
  }
}

/// Một giai đoạn giá thuê của hợp đồng (lịch sử giá, không sửa hồi tố).
class ContractTermItem {
  final double monthlyRent;
  final String effectiveFrom;
  final String effectiveTo; // rỗng = đang áp dụng

  const ContractTermItem({required this.monthlyRent, required this.effectiveFrom, this.effectiveTo = ''});
}

/// Một dòng sổ cái tiền cọc (RECEIPT = thu, OFFSET = khấu trừ, REFUND = hoàn).
class DepositEntryItem {
  final int id;
  final String entryType;
  final String entryTypeDisplay;
  final double amount;
  final String method;
  final String entryDate;
  final String note;

  const DepositEntryItem({
    required this.id,
    required this.entryType,
    required this.entryTypeDisplay,
    required this.amount,
    this.method = '',
    this.entryDate = '',
    this.note = '',
  });
}

/// Sổ cái + tóm tắt tiền cọc của một hợp đồng.
class DepositLedger {
  final double agreed; // tiền cọc theo hợp đồng
  final double received;
  final double offset;
  final double refunded;
  final double balance;
  final String status;
  final List<DepositEntryItem> entries;

  const DepositLedger({
    required this.agreed,
    required this.received,
    required this.offset,
    required this.refunded,
    required this.balance,
    required this.status,
    required this.entries,
  });

  /// Số tiền cọc còn có thể thu thêm theo hợp đồng.
  double get remainingToCollect => (agreed - received).clamp(0, double.infinity).toDouble();
}

/// Xem trước quyết toán: cọc được trừ vào công nợ, dư thì hoàn, thiếu thì khách còn nợ.
class SettlementPreview {
  final double depositBalance;
  final double billingDebt;
  final double additionalCharges;
  final double totalCharges;
  final double offset;
  final double refund;
  final double extraDue;

  const SettlementPreview({
    required this.depositBalance,
    required this.billingDebt,
    required this.additionalCharges,
    required this.totalCharges,
    required this.offset,
    required this.refund,
    required this.extraDue,
  });

  bool get hasDebt => extraDue > 0;
}

/// Kết quả một thao tác ghi hợp đồng cần đọc lại phản hồi (chấm dứt / quyết toán).
class ContractWriteResult {
  final String? error;
  final Map<String, dynamic>? data;
  final dynamic errorBody;

  const ContractWriteResult({this.error, this.data, this.errorBody});

  bool get ok => error == null;

  /// `settlement.status` trong phản hồi: COMPLETED / WAITING (null nếu không quyết toán).
  String? get settlementStatus {
    final settlement = data?['settlement'] ?? (errorBody is Map ? errorBody : null);
    return settlement is Map ? settlement['status']?.toString() : null;
  }
}

class ContractEventItem {
  final int id;
  final String eventType;
  final String eventTypeDisplay;
  final String oldEndDate;
  final String newEndDate;
  final String note;
  final String createdAt;

  const ContractEventItem({
    required this.id,
    required this.eventType,
    required this.eventTypeDisplay,
    this.oldEndDate = '',
    this.newEndDate = '',
    this.note = '',
    this.createdAt = '',
  });
}

class InvoiceItem {
  final int id;
  final int? roomId;
  final int? contractId;
  final int? tenantId;
  final String code;
  final String tenantName;
  final String roomName;
  final String propertyName;
  final int month;
  final int year;
  final String billingMonth;
  final double roomFee;
  final int electricityOld;
  final int electricityNew;
  final double electricityUnitPrice;
  final double electricityCost;
  final int waterOld;
  final int waterNew;
  final double waterUnitPrice;
  final double waterCost;
  final double otherServiceCost;
  final double totalAmount;
  final double depositCredit;
  final String paymentMethod;
  final bool hasPaymentRef;
  bool get outstanding => status == 'UNPAID' || status == 'OVERDUE';
  double get amountDue => outstanding ? totalAmount - depositCredit : 0;
  double get displayAmount => outstanding ? amountDue : totalAmount;
  final String dueDate;
  final String status; // PAID, UNPAID, OVERDUE, CANCELLED

  const InvoiceItem({
    required this.id,
    this.roomId,
    this.contractId,
    this.tenantId,
    required this.code,
    required this.tenantName,
    required this.roomName,
    required this.propertyName,
    this.month = 11,
    this.year = 2026,
    required this.billingMonth,
    this.roomFee = 0,
    this.electricityOld = 0,
    this.electricityNew = 0,
    this.electricityUnitPrice = 3500,
    this.electricityCost = 0,
    this.waterOld = 0,
    this.waterNew = 0,
    this.waterUnitPrice = 18000,
    this.waterCost = 0,
    this.otherServiceCost = 0,
    required this.totalAmount,
    this.depositCredit = 0,
    this.paymentMethod = '',
    this.hasPaymentRef = false,
    required this.dueDate,
    required this.status,
  });

  InvoiceItem copyWith({
    int? roomId,
    int? contractId,
    int? tenantId,
    String? code,
    String? tenantName,
    String? roomName,
    String? propertyName,
    int? month,
    int? year,
    String? billingMonth,
    double? roomFee,
    int? electricityOld,
    int? electricityNew,
    double? electricityUnitPrice,
    double? electricityCost,
    int? waterOld,
    int? waterNew,
    double? waterUnitPrice,
    double? waterCost,
    double? otherServiceCost,
    double? totalAmount,
    String? dueDate,
    String? status,
  }) {
    return InvoiceItem(
      id: id,
      roomId: roomId ?? this.roomId,
      contractId: contractId ?? this.contractId,
      tenantId: tenantId ?? this.tenantId,
      code: code ?? this.code,
      tenantName: tenantName ?? this.tenantName,
      roomName: roomName ?? this.roomName,
      propertyName: propertyName ?? this.propertyName,
      month: month ?? this.month,
      year: year ?? this.year,
      billingMonth: billingMonth ?? this.billingMonth,
      roomFee: roomFee ?? this.roomFee,
      electricityOld: electricityOld ?? this.electricityOld,
      electricityNew: electricityNew ?? this.electricityNew,
      electricityUnitPrice: electricityUnitPrice ?? this.electricityUnitPrice,
      electricityCost: electricityCost ?? this.electricityCost,
      waterOld: waterOld ?? this.waterOld,
      waterNew: waterNew ?? this.waterNew,
      waterUnitPrice: waterUnitPrice ?? this.waterUnitPrice,
      waterCost: waterCost ?? this.waterCost,
      otherServiceCost: otherServiceCost ?? this.otherServiceCost,
      totalAmount: totalAmount ?? this.totalAmount,
      dueDate: dueDate ?? this.dueDate,
      status: status ?? this.status,
    );
  }
}

class MaintenanceItem {
  final int id;
  final String code;
  final int roomId;
  final String roomName;
  final String propertyName;
  final String title;
  final String description;
  final String repairInfo;
  final String technicianName;
  final String createdAt;
  final String priority; // LOW, MEDIUM, HIGH
  final String status; // PENDING, IN_PROGRESS, COMPLETED, CANCELLED
  final double estimatedCost;
  final double actualCost;

  const MaintenanceItem({
    required this.id,
    required this.code,
    required this.roomId,
    required this.roomName,
    required this.propertyName,
    required this.title,
    this.description = '',
    this.repairInfo = '',
    this.technicianName = '',
    required this.createdAt,
    required this.priority,
    required this.status,
    this.estimatedCost = 0,
    this.actualCost = 0,
  });

  MaintenanceItem copyWith({
    String? code,
    int? roomId,
    String? roomName,
    String? propertyName,
    String? title,
    String? description,
    String? repairInfo,
    String? technicianName,
    String? createdAt,
    String? priority,
    String? status,
    double? estimatedCost,
    double? actualCost,
  }) {
    return MaintenanceItem(
      id: id,
      code: code ?? this.code,
      roomId: roomId ?? this.roomId,
      roomName: roomName ?? this.roomName,
      propertyName: propertyName ?? this.propertyName,
      title: title ?? this.title,
      description: description ?? this.description,
      repairInfo: repairInfo ?? this.repairInfo,
      technicianName: technicianName ?? this.technicianName,
      createdAt: createdAt ?? this.createdAt,
      priority: priority ?? this.priority,
      status: status ?? this.status,
      estimatedCost: estimatedCost ?? this.estimatedCost,
      actualCost: actualCost ?? this.actualCost,
    );
  }
}

class MaintenanceHistoryItem {
  final int id;
  final String requestCode;
  final String roomNumber;
  final String propertyName;
  final String action;
  final String previousStatus;
  final String newStatus;
  final double cost;
  final String repairContent;
  final String performedBy;
  final String repairDate;

  const MaintenanceHistoryItem({
    required this.id,
    required this.requestCode,
    required this.roomNumber,
    required this.propertyName,
    required this.action,
    this.previousStatus = '',
    this.newStatus = '',
    this.cost = 0,
    this.repairContent = '',
    this.performedBy = '',
    this.repairDate = '',
  });
}

class NotificationItem {
  final int? roomId;
  final int? userId;
  final int id;
  final String title;
  final String message;
  final String createdAt;
  final String category; // BILLING, CONTRACT, MAINTENANCE, SYSTEM
  final bool isRead;

  const NotificationItem({
    this.roomId,
    this.userId,
    required this.id,
    required this.title,
    required this.message,
    required this.createdAt,
    required this.category,
    this.isRead = false,
  });

  NotificationItem copyWith({bool? isRead}) {
    return NotificationItem(
      roomId: roomId,
      userId: userId,
      id: id,
      title: title,
      message: message,
      createdAt: createdAt,
      category: category,
      isRead: isRead ?? this.isRead,
    );
  }
}

class MonthlyRevenuePoint {
  final String monthLabel;
  final double amountInMillions;

  const MonthlyRevenuePoint({
    required this.monthLabel,
    required this.amountInMillions,
  });
}

